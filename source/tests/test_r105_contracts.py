"""Focused state, compatibility and fail-before-write contracts."""
import ctypes as C
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent;STAGE=HERE.parent;ROOT=STAGE
sys.path.insert(0,str(STAGE))
from feature_memory import FeatureMemory
from memory_exchange import export_file,import_file,normalise,MAX_BYTES
from native_components import locate_core,core_capabilities
from camera_projection import camera_centers, projection_evidence
from workshop_runtime import WorkshopUnavailable


class MemoryContracts(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory(dir=HERE);self.folder=Path(self.dir.name)
        self.memory=FeatureMemory(self.folder/'memory.json')
        self.memory.data['enabled']=True
        key=self.memory.visit(dict(key='save-a',label='A'))
        self.memory.remember(key,dict(cheats={'god_mode':True,'future_feature':True,'preserve_camps':False},hud={'hud':True}))
        self.memory.flush()
    def tearDown(self):self.dir.cleanup()
    def test_export_is_legacy_schema_one_and_no_whitelist_override(self):
        output=self.folder/'export.json';self.assertEqual(export_file(self.memory,output),1)
        old=FeatureMemory(output)
        self.assertTrue(old.data['profiles']['external:save-a']['snapshot']['cheats']['future_feature'])
        self.assertNotIn('preserve_camps',old.data['profiles']['external:save-a']['snapshot']['cheats'])
    def test_import_merges_and_keeps_undo(self):
        other=FeatureMemory(self.folder/'other.json');other.visit(dict(key='save-b',label='B'))
        output=self.folder/'export.json';export_file(self.memory,output)
        other.flush();self.assertEqual(import_file(other,output),1)
        self.assertEqual(len(other.data['profiles']),2)
        self.assertTrue(other.path.with_suffix('.before-import.json').is_file())
    def test_raw_old_file_import(self):
        path=self.folder/'old.json';path.write_text(json.dumps(self.memory.data),encoding='utf-8')
        self.assertEqual(import_file(self.memory,path),1)
    def test_envelope_and_unknown_fields(self):
        raw=dict(self.memory.data,unknown_future_setting=True)
        clean=normalise(dict(format='Crownwatch.FeatureMemory',version=1,data=raw))
        self.assertEqual(clean['schema'],1)
    def test_invalid_and_too_large_leave_memory_unchanged(self):
        before=json.dumps(self.memory.data,sort_keys=True)
        path=self.folder/'bad.json';path.write_text('{"schema":7}',encoding='utf-8')
        with self.assertRaises(ValueError):import_file(self.memory,path)
        path.write_bytes(b' '* (MAX_BYTES+1))
        with self.assertRaises(ValueError):import_file(self.memory,path)
        self.assertEqual(before,json.dumps(self.memory.data,sort_keys=True))
    def test_bounded_profile_import(self):
        raw=dict(schema=1,profiles={f'external:{i}':dict(label='X',updated=i) for i in range(500)})
        self.assertEqual(len(normalise(raw)['profiles']),128)


class NativePairContracts(unittest.TestCase):
    def test_actual_pair_and_all_new_entrypoints(self):
        path=locate_core(STAGE/'KingdomTrainer.pyw','build')
        self.assertEqual(Path(path),STAGE/'trainer_core.dll')
        self.assertTrue(all(core_capabilities(C.CDLL(path)).values()))
    def test_unpaired_old_cwd_core_never_borrowed(self):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            self.assertIsNone(locate_core(Path(folder)/'entry.py','build'))
    def test_malformed_manifest_ignored(self):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            p=Path(folder);(p/'trainer_core.dll').write_bytes(b'wrong')
            (p/'core_manifest.json').write_text('{"core_sha256":"bad"}',encoding='utf-8')
            self.assertIsNone(locate_core(p/'entry.py','build'))


class Camera:
    pid = 1
    module_base = 2
    h_process = 1
    _scene_generation = 0

    def __init__(self):
        self.native = {3: 4, 5: 6}
        self.centers = {3: 12., 5: 100.}

    def read_ptr(self, address):
        return self.native.get(address - 0x10, 0)

    def get_transform_x(self, camera):
        return self.centers.get(camera)


class ProjectionContracts(unittest.TestCase):
    process = (1, 2, 0)
    views = ({'_camera': 3, '_camera_native': 4}, {'_camera': 5, '_camera_native': 6})

    def test_always_uses_final_transform_even_after_warming_up(self):
        game = Camera()
        for _ in range(6):
            self.assertEqual(camera_centers(game, self.process, 0, self.views), (12., 100.))
        game.centers[3] = 13.
        self.assertEqual(camera_centers(game, self.process, 0, self.views), (13., 100.))

    def test_split_views_hold_together_for_short_read_gap_and_resume(self):
        game = Camera()
        with patch('camera_projection.time.perf_counter', side_effect=(1., 1.02, 1.2, 1.21)):
            self.assertEqual(camera_centers(game, self.process, 0, self.views), (12., 100.))
            game.centers.update({3: 13., 5: None})
            self.assertEqual(camera_centers(game, self.process, 0, self.views), (12., 100.))
            self.assertIsNone(camera_centers(game, self.process, 0, self.views))
            game.centers[5] = 110.
            self.assertEqual(camera_centers(game, self.process, 0, self.views), (13., 110.))

    def test_hold_never_crosses_scene_process_or_camera_replacement(self):
        game = Camera()
        self.assertEqual(camera_centers(game, self.process, 0, self.views), (12., 100.))
        game.native[5] = 7
        self.assertIsNone(camera_centers(game, self.process, 0, self.views))
        game.native[5] = 6
        game.centers[3] = None
        game._scene_generation = 1
        self.assertIsNone(camera_centers(game, self.process, 1, self.views))
        game._process_generation = 1
        self.assertIsNone(camera_centers(game, (1, 2, 1), 0, self.views))
        self.assertIsNone(camera_centers(game, (1, 2, 1), 1, self.views))

    def test_rejects_camera_sample_if_scene_changes_mid_read(self):
        game = Camera()
        def read(camera):
            game._scene_generation += 1
            return 42.
        game.get_transform_x = read
        self.assertIsNone(camera_centers(game, self.process, 0, self.views))

    def test_feedback_uses_only_recent_samples_from_the_current_scene(self):
        game = Camera()
        with patch('camera_projection.time.perf_counter', side_effect=(1., 1.03, 1.1, 1.3)):
            camera_centers(game, self.process, 0, self.views)
            self.assertEqual(projection_evidence(game), {'verified_cameras': 2, 'source': 'camera_transform'})
            game._scene_generation = 1
            self.assertEqual(projection_evidence(game)['verified_cameras'], 0)
            game._scene_generation = 0
            self.assertEqual(projection_evidence(game)['verified_cameras'], 0)


class DowngradeContracts(unittest.TestCase):
    def service(self):
        from building_downgrade import BuildingDowngrade
        from types import SimpleNamespace
        service=BuildingDowngrade.__new__(BuildingDowngrade)
        service.game=SimpleNamespace(read_ptr=lambda _:9,_get_workshop_runtime=lambda:object())
        service.refund_quote=lambda *args:(9,1,9)
        service._downgrade=lambda *args:(True,'Tower3 -> Tower2')
        return service
    def test_off_never_queries_or_calls_refund(self):
        service=self.service();service.refund_quote=lambda *_:self.fail('queried while off')
        self.assertEqual(service.downgrade({},'scope'),(True,'Tower3 -> Tower2'))
    def test_rejected_quote_does_not_downgrade(self):
        service=self.service();service._downgrade=lambda *_:self.fail('mutated on failed preflight')
        def reject(*_):raise WorkshopUnavailable('full')
        service.refund_quote=reject
        with self.assertRaises(WorkshopUnavailable):service.downgrade({},'scope',True)
    def test_confirmed_refund_once_and_unknown_not_retried(self):
        service=self.service()
        with patch('building_downgrade.scope',return_value='scope'),patch('building_downgrade.record_demolition'),patch('resource_grants.grant_resource',return_value={}) as grant:
            ok,message=service.downgrade({},'scope',True)
            self.assertTrue(ok);self.assertIn('9',message);self.assertEqual(grant.call_count,1)
        with patch('building_downgrade.scope',return_value='scope'),patch('building_downgrade.record_demolition'),patch('resource_grants.grant_resource',side_effect=WorkshopUnavailable('unknown')) as grant:
            ok,message=service.downgrade({},'scope',True)
            self.assertTrue(ok);self.assertIn('待确认',message);self.assertEqual(grant.call_count,1)


class PointerContracts(unittest.TestCase):
    def test_native_cursor_flag_does_not_hide_selected_custom_pointer(self):
        from mouse_pointer import pointer_position
        self.assertEqual(pointer_position((1,0,0,1920,1080),7,7,(30,30),True),(30,30,1))
        self.assertIsNone(pointer_position((1,0,0,1920,1080),7,8,(30,30),False))


if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result=unittest.TextTestRunner(verbosity=1).run(suite)
    (HERE/'contracts.json').write_text(json.dumps(dict(tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),game_attached=False)),encoding='utf-8')
    sys.exit(not result.wasSuccessful())
