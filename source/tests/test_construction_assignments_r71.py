"""Real native contracts and byte-addressed worker/task data; no live process."""
from hashlib import sha256
from types import SimpleNamespace
import struct

import pefile
import pytest

import advisor_reader as module
from advisor_reader import AdvisorReader,ConstructionAssignments
from game_compatibility import bindings_for
from game_fingerprint import FingerprintCollector
from test_construction_pipeline_r70 import ConstructionImage,construction_native_body


@pytest.fixture(autouse=True)
def semantic_clock(monkeypatch):
    # These tests assert assignment semantics and batch size, not host scheduling.
    # The production 1 ms budget is unchanged. R77 reproduces the same deferred
    # result on R76 and R77 when a simulated deschedule consumes that budget.
    monkeypatch.setattr(module,'time',SimpleNamespace(perf_counter=lambda:0.,monotonic=module.time.monotonic))


@pytest.fixture(scope='module')
def worker_native_image(installed_game_image, tmp_path_factory, construction_native_body):
    root = tmp_path_factory.mktemp('construction-fingerprints')
    report = FingerprintCollector(root).collect(installed_game_image.parent)['compatibility']
    if not report['verified']:
        pytest.skip('Requires an installed game build with verified HUD reads')
    bindings = bindings_for(report['binding_family'])
    progress_rva = next(rva for rva, key in module.BUILD_READS.items() if key == 'construction_more_work')
    contracts = dict(ConstructionAssignments.CONTRACTS)
    contracts['get_NeedsMoreWork'] = (
        progress_rva, len(construction_native_body), sha256(construction_native_body).hexdigest()
    )
    methods = {}
    with pefile.PE(str(installed_game_image),fast_load=True) as pe, installed_game_image.open('rb') as stream:
        for name, (original, size, digest) in contracts.items():
            if bindings.hud.attach_layout is not None:
                rva, size, digest = bindings.hud.reads[module.BUILD_READS[original]]
            else:
                rva = bindings.hud.rva(original)
                digest = bindings.hud.digests.get(digest, digest)
            stream.seek(pe.get_offset_from_rva(rva))
            body = stream.read(size)
            assert len(body) == size and sha256(body).hexdigest() == digest, name
            methods[name] = (rva, body)
    return bindings, methods


class WorkerImage(ConstructionImage):
    def __init__(self, body, bindings, methods):
        self.game_bindings = bindings
        self.method_rvas = {name: rva for name, (rva, _) in methods.items()}
        self.sampled_reads = {
            (self.base + rva, len(data)): (name, data) for name, (rva, data) in methods.items()
        }
        self.worker_fault = False
        super().__init__(body)
        self.worker_methods = {}
        self.put(self.native_info, '<Q', self.base + self.method_rvas['get_NeedsMoreWork'])
        self.worker_class=self.allocate();self.members=[]
        self.assignment_registry=self.object('HashSet`1',{'_slots':0x18,'_count':0x20,
            '_lastIndex':0x24,'_freeList':0x28,'_version':0x38})
        self.put(self.kingdom+0x190,'<Q',self.assignment_registry);self.set_workers(())
        self.assignment_writes=0

    def set_workers(self,members):
        self.members=list(members);slots=self.allocate(max(0x400,0x20+16*len(members)))
        self.put(slots+0x18,'<i',len(members));self.put(self.assignment_registry+0x18,'<Q',slots)
        self.put(self.assignment_registry+0x20,'<i',len(members))
        self.put(self.assignment_registry+0x24,'<i',len(members))
        self.put(self.assignment_registry+0x28,'<i',-1);self.put(self.assignment_registry+0x38,'<i',1)
        for i,obj in enumerate(members):self.put(slots+0x20+16*i,'<iiQ',1,0,obj)

    def add_worker(self,current=0,queued=0):
        worker=self.component('Worker',{'_currentWork':0xC0,'_queuedWork':0xC8})
        self.put(worker,'<Q',self.worker_class)
        self.put(worker+0xC0,'<QQ',current,queued)
        self.set_workers((*self.members,worker));return worker

    def method_info(self,obj,name,count):
        if self.class_name(obj)=='Worker':
            assert name in ConstructionAssignments.CONTRACTS and count==1
            if name not in self.worker_methods:
                info = self.allocate()
                self.put(info, '<Q', self.base + self.method_rvas[name])
                self.worker_methods[name] = info
            return self.worker_methods[name]
        return super().method_info(obj,name,count)

    def read_mem(self, at, size):
        sample = self.sampled_reads.get((at, size))
        if sample is not None:
            name, body = sample
            if self.worker_fault and name in ConstructionAssignments.CONTRACTS:
                return bytes([body[0] ^ 1]) + body[1:]
            return body
        return super().read_mem(at, size)


@pytest.fixture
def worker_image(construction_native_body, worker_native_image):
    return WorkerImage(construction_native_body, *worker_native_image)


def snapshot(image,service=None,**options):
    return (service or AdvisorReader()).read(image,{'stats':{'workers':len(image.members)}},
        dict(construction_list=True,**options),now=10.)


def test_actual_assignment_and_current_work_fields_deduplicate_workers(worker_image):
    image=worker_image;left=image.add_building(x=-5);right=image.add_building(x=8)
    image.add_worker(current=left,queued=left)
    image.add_worker(queued=left)
    image.add_worker(current=right)
    result=snapshot(image);rows={r['target'][0]:r['construction'] for r in result['facilities']}
    assert rows[left]['assigned']==2 and rows[left]['current_workers']==1 and rows[left]['queued_workers']==1
    assert rows[right]['assigned']==1 and rows[right]['current_workers']==1 and rows[right]['queued_workers']==0


def test_zero_is_shown_only_after_complete_valid_worker_registry(worker_image):
    image=worker_image;job=image.add_building();image.add_worker()
    assert snapshot(image)['facilities'][0]['construction']['assigned']==0
    image.put(image.assignment_registry+0x24,'<i',5000)
    assert snapshot(image)['facilities'][0]['construction']['assigned'] is None


def test_mismatched_native_contract_stays_unknown(worker_image):
    image=worker_image;job=image.add_building();image.add_worker(current=job);image.worker_fault=True
    row=snapshot(image)['facilities'][0]['construction']
    assert row['assigned'] is None and row['current_workers'] is None


def test_unreadable_or_different_worker_field_layout_stays_unknown(worker_image):
    image=worker_image;job=image.add_building();worker=image.add_worker(current=job)
    image.shapes[worker]['_queuedWork']=0xD0
    assert snapshot(image)['facilities'][0]['construction']['assigned'] is None


def test_incomplete_batch_is_unknown_and_later_publishes_full_counts(worker_image,monkeypatch):
    image=worker_image;job=image.add_building()
    for _ in range(4):image.add_worker(current=job)
    service=AdvisorReader();service.assignments.BATCH=2
    first=snapshot(image,service)['facilities'][0]['construction']
    assert first['assigned'] is None
    second=snapshot(image,service)['facilities'][0]['construction']
    assert second['assigned']==4 and service.assignments.metrics['max_batch']==2


def test_real_budget_yields_after_deschedule_and_eventually_finishes(worker_image,monkeypatch):
    image=worker_image;job=image.add_building()
    for _ in range(4):image.add_worker(current=job)
    value=[0.]
    def preempted_clock():value[0]+=.002;return value[0]
    monkeypatch.setattr(module.time,'perf_counter',preempted_clock)
    service=AdvisorReader();counts=[]
    for _ in range(5):counts.append(snapshot(image,service)['facilities'][0]['construction']['assigned'])
    assert service.assignments.BUDGET==.001 and counts[0] is None and 4 in counts


def test_scene_mismatch_never_claims_foreign_worker_assigned(worker_image):
    image=worker_image;job=image.add_building();worker=image.add_worker(current=job)
    native=image.read_ptr(worker+0x10);go=image.read_ptr(native+0x20);array=image.read_ptr(go+0x20)
    transform=image.read_ptr(array+8);scene=image.read_ptr(transform+0x88)
    image.put(scene+8,'<i',image.scene+1)
    assert snapshot(image)['facilities'][0]['construction']['assigned'] is None


def test_assignment_path_does_no_game_reads_when_list_switch_is_off(worker_image):
    image=worker_image;job=image.add_building();image.add_worker(current=job)
    image.reads=[];result=AdvisorReader().read(image,{'stats':{'workers':1}},dict(construction=True),now=10.)
    assert result['facilities'][0]['construction']['assigned'] is None
    forbidden={image.assignment_registry+offset for offset in (0x18,0x24,0x38)}
    assert not any(at in forbidden for at,size in image.reads)


def test_no_jobs_means_no_worker_assignment_scan(worker_image):
    image=worker_image;image.add_worker();image.reads=[]
    assert not snapshot(image)['facilities']
    assert not any(at==image.assignment_registry+0x18 for at,size in image.reads)


def test_scene_reset_discards_prior_assignment_snapshot(worker_image):
    image=worker_image;job=image.add_building();image.add_worker(current=job)
    service=AdvisorReader();assert snapshot(image,service)['facilities'][0]['construction']['assigned']==1
    service.assignments.BATCH=0;image._scene_generation+=1
    result=snapshot(image,service)['facilities'][0]['construction']
    assert result['assigned'] is None


def test_reused_building_pointer_does_not_reuse_old_native_allocation(worker_image):
    image=worker_image;job=image.add_building();image.add_worker(current=job)
    reader=AdvisorReader();first=snapshot(image,reader)['facilities'][0]
    assert first['construction']['assigned']==1
    # Test the allocation layer directly: the facility reader separately validates
    # the new native site's complete scene/GO identity before publishing it.
    changed=dict(first,target=(*first['target'][:3],first['target'][3]+0x1000))
    reader.assignments.BATCH=0
    result=reader.assignments.read(image,image,image.kingdom,reader.assignments.scope,[changed],12.,image.scene)
    assert job not in result


def test_assignment_calls_are_queries_only_and_never_modify_game(worker_image):
    image=worker_image;job=image.add_building();image.add_worker(current=job)
    before=dict(image.memory);service=AdvisorReader();snapshot(image,service)
    # Only the fixture lazily creates its local method-info records.
    allowed={at+i for at in image.worker_methods.values() for i in range(0x400)}
    assert all(image.memory[at]==value for at,value in before.items() if at not in allowed)
    assert service.metrics['calls']==0


def test_slow_reads_stop_after_one_worker_within_soft_budget(worker_image,monkeypatch):
    image=worker_image;job=image.add_building()
    for _ in range(8):image.add_worker(current=job)
    reader=AdvisorReader();facts=reader.read(image,{'stats':{'workers':8}},dict(construction=True),now=10.)
    original=image.read_mem;clock=[0.]
    def slow(at,size):
        clock[0]+=.002
        return original(at,size)
    image.read_mem=slow
    monkeypatch.setattr(module.time,'perf_counter',lambda:clock[0])
    result=reader.assignments.read(image,image,image.kingdom,reader.scope,facts['facilities'],10.,image.scene)
    assert result=={} and reader.assignments.metrics['max_batch']==1


def test_overlong_sweep_is_not_published_as_a_current_zero_or_count(worker_image):
    image=worker_image;job=image.add_building()
    for _ in range(2):image.add_worker(current=job)
    reader=AdvisorReader();facts=reader.read(image,{'stats':{'workers':2}},dict(construction=True),now=10.)
    reader.assignments.BATCH=1
    first=reader.assignments.read(image,image,image.kingdom,reader.scope,facts['facilities'],10.,image.scene)
    second=reader.assignments.read(image,image,image.kingdom,reader.scope,facts['facilities'],16.,image.scene)
    assert first==second=={}
