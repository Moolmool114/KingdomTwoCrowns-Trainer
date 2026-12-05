"""Bounded cached evidence. Never reads game memory, files, network or Tk variables."""
from collections import deque
from copy import deepcopy
from datetime import datetime,timezone
import json
import logging
import math
from pathlib import PurePath
import sys
import threading
import time
import traceback
from diagnostic_metrics import ScanMetrics

def utc_now():return datetime.now(timezone.utc).isoformat(timespec='milliseconds')
FEATURE_KEYS={0:'god_mode',1:'infinite_stamina',2:'free_spend',6:'invulnerable_walls',7:'super_build',
              10:'citizens_invulnerable',25:'treasury_link',26:'wallet_capacity'}

def cached_wallet(game,now=None):
    audit=getattr(game,'_wallet_audit',None)
    value=getattr(audit,'last_valid',None)
    if not isinstance(value,dict):return None
    rows=[]
    for row in value.get('wallets',())[:2]:
        rows.append({key:deepcopy(row.get(key)) for key in ('player','capacity','physical_display','auto_drop','currency')})
    sampled=getattr(audit,'last_valid_at',None)
    age=round(max(0.,now-sampled),3) if isinstance(now,(int,float)) and isinstance(sampled,(int,float)) else None
    return dict(source='last_successful_wallet_audit',captured_at=getattr(audit,'last_valid_utc',None),
                age_s_at_capture=age,wallets=rows,
                money_cheats=dict(value.get('money_cheats',{})),native_infinite_money=value.get('native_infinite_money'))

def cached_save(game):
    # Only numerical context already read by the existing game-context detector.
    data=getattr(game,'_save_cache',{}).get('json',{})
    index=data.get('_currentCampaign');rows=data.get('campaigns',())
    if not isinstance(index,int) or isinstance(index,bool) or not 0<=index<len(rows):return None
    source=rows[index]
    return dict(source='last_disk_save_context',slot=index+1,
                **{key:source.get(key) for key in ('biomeIndex','currentLand','totalGameDays')})


def cached_navigation(value):
    if not value:return None
    stocks=value.get('shop_stocks');camps=value.get('camp_counts')
    inventory={}
    for role in ('bow','hammer','scythe','bread'):
        counts=[row[2] for row in stocks if row[1]==role] if stocks is not None else None
        inventory[role]=sum(counts) if counts is not None and all(isinstance(n,int) and n>=0 for n in counts) else None
    recruits=[row[1] for row in camps] if camps is not None else None
    return dict(source='cached_navigation',marker_count=len(value.get('markers',())),inventory=inventory,
        recruitable=sum(recruits) if recruits is not None and all(isinstance(n,int) and n>=0 for n in recruits) else None,
        camp_sites=len(camps) if camps is not None else None)

class RuntimeDiagnostics:
    def __init__(self,clock=time.monotonic,logger=None):
        self.clock=clock;self.lock=threading.RLock();self.started=utc_now();self.started_mono=clock()
        self.due=0.;self.sequence=0;self.events=deque(maxlen=96);self.failures=deque(maxlen=12)
        self.phase='not_connected';self.phase_at=self.started;self.last_connected=None;self.last_gameplay=None
        self.last_features={};self.last_active_features={};self.observed={};self.observed_at=None
        self.perf={'samples':0,'scan_ms_max':None,'scan_ms_latest':None}
        self.failure_counts={};self.error_due={};self.error_suppressed={}
        self.feature_history={};self.logger=logger;self.summary_due=0.
        self.timeline=deque(maxlen=120);self.scan_points=deque(maxlen=120);self.render_points=deque(maxlen=120)
        self.issue_mark=None;self.last_gameplay_mono=None;self.last_sampling=None
        self.lifecycle_events=deque(maxlen=32);self.feature_events=deque(maxlen=96);self.event_counts={}
        self.last_process_detection=None;self.last_attach_failure=None;self.last_disconnection=None
        self.last_scene_change=None;self.last_reset=None;self.observed_scope=None;self.observation_valid=False
        self.currency_evidence={};self.intents={};self.scan_metrics=ScanMetrics(clock)
        self.diagnostic_health={'failure_count':0,'last_operation':None,'last_error_type':None}
        self.native_failures=deque(maxlen=8);self.native_failure_captures=deque(maxlen=4);self.last_process_end=None
        self.connection_checks=deque(maxlen=12);self.movement_checks=deque(maxlen=12);self.resource_attempts=deque(maxlen=12)

    def event(self,event_kind=None,**data):
        # Older keyword-only callers may still supply kind as the event name.
        if event_kind is None:event_kind=data.pop('kind')
        with self.lock:
            self.sequence+=1
            reserved={key:data.pop(key) for key in ('sequence','time','elapsed_s','kind') if key in data}
            row=dict(data,sequence=self.sequence,time=utc_now(),elapsed_s=round(self.clock()-self.started_mono,3),kind=event_kind)
            if reserved:row['data']=dict(payload=row['data'],**reserved) if 'data' in row else reserved
            self.events.append(row)
            self.event_counts[event_kind]=self.event_counts.get(event_kind,0)+1
            if event_kind in ('phase','connected','process_detected','attach_failed','disconnected','scene_invalidated','reset_requested','process_end'):
                self.lifecycle_events.append(row)
            elif event_kind in ('feature_intent','feature_request','feature_observed','operation_receipt','resource_receipt'):
                self.feature_events.append(row)
            return row

    def native_failure(self,evidence):
        with self.lock:
            row=self.event('native_failure',**evidence);self.native_failures.append(row)
            if evidence.get('guard_capture',{}).get('status') not in (None,'rate_limited'):
                self.native_failure_captures.append(row)
            if self.logger:self.logger.warning('[FEATURE_FAILURE_EVIDENCE] %s',json.dumps(row,ensure_ascii=False,separators=(',',':')))
            return row

    def process_end(self,evidence):
        with self.lock:
            self.last_process_end=self.event('process_end',**evidence)
            if self.logger:self.logger.info('[PROCESS_END_EVIDENCE] %s',json.dumps(self.last_process_end,ensure_ascii=False,separators=(',',':')))

    def process_detected(self,pid):
        with self.lock:
            previous=(self.last_process_detection or {}).get('pid')
            self.last_process_detection=dict(time=utc_now(),pid=pid,detected=bool(pid),source='existing_process_enumeration')
            if pid!=previous:self.event('process_detected',pid=pid,detected=bool(pid))

    def attach_failed(self,pid,status,generation):
        with self.lock:
            self.last_attach_failure=self.event('attach_failed',pid=pid,core_status=str(status)[:1200],process_generation=generation)

    def connection_check(self,pid,generation,stage,result,report=None,error_code=None):
        report=report or {};compat=report.get('compatibility') or {}
        files=report.get('files') or {};approval=compat.get('approval') or {}
        data=dict(pid=pid,process_generation=generation,stage=stage,result=result,
                  error_code=error_code,version=report.get('game_version'),
                  build_info=(files.get('BuildInfo.txt') or {}).get('status'),
                  metadata=(report.get('metadata') or {}).get('status'),
                  verified=compat.get('verified'),family=compat.get('binding_family'),
                  official_rule=compat.get('official_revision'),steam_build=approval.get('steam_build'),
                  hashes_match=report.get('build_checks'))
        with self.lock:
            if self.connection_checks and all(self.connection_checks[-1].get(key)==value for key,value in data.items()):
                return
            self.connection_checks.append(self.event('connection_check',**data))

    def movement_check(self,report,generation,scene):
        with self.lock:
            self.movement_checks.append(self.event('monarch_speed_receipt',report=report,
                process_generation=generation,scene_generation=scene))

    def resource_attempt(self,report,generation,scene):
        with self.lock:
            self.resource_attempts.append(self.event('resource_grant_attempt',report=report,
                process_generation=generation,scene_generation=scene))

    def disconnected(self,reason,was_attached=False):
        with self.lock:
            if not was_attached and self.phase in ('not_connected','disconnected'):return
            self.last_disconnection=self.event('disconnected',reason=reason or 'unspecified',was_attached=bool(was_attached))
            self.observation_valid=False
            self.set_phase('disconnected',reason)

    def scene_invalidated(self,reason,generation):
        with self.lock:
            self.last_scene_change=self.event('scene_invalidated',reason=reason,scene_generation=generation)
            self.observation_valid=False

    def reset_requested(self,reason,features=None,exempt=()):
        with self.lock:
            keys=[str(k) for k,v in (features or {}).items() if v and k not in exempt][:128]
            self.last_reset=self.event('reset_requested',reason=reason,features=keys,exempt=list(exempt),stage='requested_only')
            for key in keys:self.feature_history.setdefault(key,{}).update(last_reset_requested_at=self.last_reset['time'],last_reset_reason=reason)

    def intent(self,key,requested,origin,generation):
        key=str(key)[:80]
        with self.lock:
            row=self.event('feature_intent',feature=key,requested=requested,origin=origin,scene_generation=generation)
            if len(self.intents)>=128 and key not in self.intents:self.intents.pop(next(iter(self.intents)))
            self.intents[key]=row
            self.feature_history.setdefault(key,{}).update(last_request_origin=origin,last_request_at=row['time'],last_requested=requested)

    def diagnostic_problem(self,operation,error):
        # No recursive logging or game access if the evidence collector fails.
        with self.lock:
            self.diagnostic_health.update(failure_count=self.diagnostic_health['failure_count']+1,
                last_operation=operation,last_error_type=type(error).__name__)

    def set_phase(self,phase,reason=None):
        with self.lock:
            if phase==self.phase:return
            self.phase=phase;self.phase_at=utc_now();self.event('phase',phase=phase,reason=reason)
            if self.logger and phase=='disconnected' and self.last_gameplay:
                self.logger.info('[RUNTIME_LAST_VALID] %s',json.dumps(self.last_gameplay,ensure_ascii=False,separators=(',',':')))

    def attached(self,core_status,version,generation):
        with self.lock:
            self.observation_valid=False
            self.last_connected=dict(time=utc_now(),core_status=str(core_status)[:1200],game_version=version,
                                     process_generation=generation)
            self.set_phase('connected');event=self.event('connected',game_version=version,process_generation=generation)
            self.last_connected['sequence']=event['sequence']

    def feature(self,code,requested,success,generation):
        with self.lock:
            event=self.event('feature_request',code=str(code),requested=bool(requested),native_success=bool(success),scene_generation=generation)
            history=self.feature_history.setdefault(FEATURE_KEYS.get(code,'native_'+str(code)),{})
            history.update(last_native_request=bool(requested),last_native_success=bool(success),last_native_at=event['time'])
            history['native_result_scope']='operation_return_only'
            if success:history['last_on_at' if requested else 'last_off_at']=event['time']

    def observe(self,states,unknown=(),scope=None):
        with self.lock:
            values={str(k):bool(v) for k,v in states.items()}
            for key in unknown:values[str(key)]=None
            if values!=self.observed or scope!=self.observed_scope:
                changed=values if scope!=self.observed_scope else {key:value for key,value in values.items() if key not in self.observed or value!=self.observed[key]}
                self.event('feature_observed',changed=changed,scope=scope,evidence_level='configuration_observed')
                self.observed=values;self.observed_at=utc_now()
                for key,value in changed.items():
                    self.feature_history.setdefault(key,{}).update(last_observed=value,observed_at=self.observed_at,
                        evidence_level='configuration_observed',observed_scope=scope)
            self.observed_at=utc_now();self.observed_scope=scope;self.observation_valid=scope is not None

    def sample(self,owner,ready,status,now):
        # The hot path is a deadline comparison; no copies or locks before due.
        if now<self.due:return False
        self.due=now+1.
        game=owner.hooker
        with self.lock:
            phase='playing' if ready else 'connected_waiting' if getattr(game,'h_process',None) else 'disconnected'
            self.set_phase(phase)
            features={str(key):bool(value) for key,value in getattr(owner,'cheat_states',{}).items()}
            if features!=self.last_features:
                delta={key:value for key,value in features.items() if key not in self.last_features or value!=self.last_features[key]}
                self.event('feature_display',changed=delta);self.last_features=features
                for key,on in delta.items():
                    self.feature_history.setdefault(key,{}).update(last_displayed=on,displayed_at=utc_now())
            active={key:True for key,on in features.items() if on}
            if active:self.last_active_features=dict(time=utc_now(),features=active)
            visible=getattr(owner,'_hud_sampling_visible',None);paused=getattr(owner,'_hud_pause_hidden',None)
            options=getattr(owner,'_hud_options',{})
            reason='scene_not_ready' if not ready else 'hud_disabled' if options.get('hud') is False else 'background_or_minimized' if visible is False else 'menu_hidden' if paused else 'status_unavailable' if status is None else 'sampled'
            self.last_sampling=dict(time=utc_now(),reason=reason,hud_visible=visible,menu_hidden=paused,
                queue=dict(workshop_pending=len(getattr(owner,'_workshop_pending',()) or ()),remote_pending=bool(getattr(owner,'_remote_pending',False)),
                    resource_pending=bool(getattr(owner,'_resource_pending',False)),memory_guard=bool(getattr(owner,'_memory_guard_pending',False))))
            if not ready:return True
            stats=(status or {}).get('stats') or {}
            nav=(status or {}).get('navigation') or {}
            advisor=(status or {}).get('advisor') or {}
            scan=getattr(game,'_hud_scan_ms',None)
            if reason=='sampled' and isinstance(scan,(int,float)) and 0<=scan<60000:
                self.perf.update(samples=self.perf['samples']+1,scan_ms_latest=round(scan,3),
                                 scan_ms_max=max(self.perf['scan_ms_max'] or 0,round(scan,3)))
                self.scan_points.append(round(scan,3))
            render=getattr(owner,'_diagnostic_last_render',None)
            render_valid=isinstance(render,(tuple,list)) and len(render)==6 and isinstance(render[0],(int,float)) and math.isfinite(render[0]) and isinstance(render[5],(int,float)) and 0<=now-render[5]<=2
            if render_valid:
                self.render_points.append(round(render[0],3))
            link=getattr(game,'_treasury_link',None)
            self.last_gameplay=dict(time=utc_now(),source='cached_existing_sampler',
                scene_generation=getattr(game,'_scene_generation',0),process_generation=getattr(game,'_process_generation',0),
                features=features,observed_features=dict(self.observed),observed_at=self.observed_at,
                observation_valid=self.observation_valid,observed_scope=deepcopy(self.observed_scope),
                hud_options=deepcopy(options),wallet=cached_wallet(game,now),save_context=cached_save(game),
                game_context=deepcopy(getattr(owner,'_diagnostic_game_context',None)),
                sampling=deepcopy(self.last_sampling),
                treasury=dict(status=getattr(link,'status',None),overflow_blocked=getattr(link,'overflow_blocked',None),
                    stored_overflow=getattr(link,'stored_overflow',None),purse=deepcopy(getattr(link,'purse_evidence',None))) if link else None,
                render=dict(tick_ms=round(render[0],3),follow_limit=render[1],content_limit=render[2],
                    painted=render[3],followed=render[4]) if render_valid else None,
                navigation=cached_navigation(nav),
                management={key:deepcopy((status or {}).get('kingdom_information',{}).get(key)) for key in ('context','units','farmers')} if (status or {}).get('kingdom_information') else None,
                viewports=[{key:view.get(key) for key in ('player','rect','cam_w')} for view in (status or {}).get('views',())[:2]],
                stamina=[dict(player=v.get('player'),**{k:v['steed'].get(k) for k in ('stamina','well_fed','tired')})
                    for v in (status or {}).get('views',())[:2] if isinstance(v.get('steed'),dict)],
                stats={key:stats.get(key) for key in ('archers','workers','farmers','beggars','citizens','banker_present','banker_held','bank_gold') if key in stats},
                frame=dict(available=status is not None,viewports=len((status or {}).get('views',())),
                    citizens=len((status or {}).get('on_screen_citizens',())),enemies=len((status or {}).get('on_screen_greeds',())),
                    structures=len((status or {}).get('on_screen_structures',())),
                    clock=deepcopy(nav.get('clock')),npc_coverage=deepcopy(getattr(game,'_npc_diagnostics',None)),
                    advisor_rows={key:len(advisor.get(key) or ()) for key in
                                  ('construction','construction_list','skills','facility_stock')}))
            self.last_gameplay_mono=now
            self.timeline.append(dict(time=self.last_gameplay['time'],scene_generation=self.last_gameplay['scene_generation'],
                process_generation=self.last_gameplay['process_generation'],features=deepcopy(features),
                wallet=deepcopy(self.last_gameplay['wallet']),stats=deepcopy(self.last_gameplay['stats']),
                sampling_reason=reason,scan_ms=scan if reason=='sampled' else None))
            if self.logger and now>=self.summary_due:
                self.summary_due=now+60.
                brief=dict(phase=phase,scene_generation=self.last_gameplay['scene_generation'],features=active,
                    wallet=self.last_gameplay['wallet'],stats=self.last_gameplay['stats'],performance=self.perf,
                    recent=list(self.timeline)[-5:])
                self.logger.debug('[RUNTIME_SUMMARY] %s',json.dumps(brief,ensure_ascii=False,separators=(',',':')))
            return True

    def mark(self):
        with self.lock:
            point=self.event('issue_mark',phase=self.phase)
            self.issue_mark=dict(time=point['time'],phase=self.phase,last_gameplay=deepcopy(self.last_gameplay),
                sampling=deepcopy(self.last_sampling),recent=deepcopy(list(self.timeline)[-30:]))
            if self.logger:self.logger.info('[ISSUE_MARK] %s',json.dumps(self.issue_mark,ensure_ascii=False,separators=(',',':')))
            return dict(time=point['time'],phase=self.phase,available=self.last_gameplay is not None)

    def receipt(self,source,result,generation=None):
        target=result.get('target') or {}
        data={key:result.get(key) for key in ('action','status','before','after','stage','free','player')}
        for key in ('before','after'):
            if not isinstance(data[key],int) or data[key]<0:data[key]=None
        data['target']={key:target.get(key) for key in ('kind','name','role','price','stock','count','maximum') if key in target}
        data['target_source']='inspection_before_request'
        with self.lock:
            evidence=self._currency_check(data['before'],data['after'],target.get('price'),bool(data['free']),data['status'])
            data['currency_evidence']=evidence
            action=data.get('action');action=action if action in ('recruit','house','bow','hammer','scythe','bread') else 'unknown'
            player=data.get('player') if data.get('player') in (1,2) else None
            self.currency_evidence[f'remote:{action}:P{player}']=dict(time=utc_now(),**evidence)
            event=self.event('operation_receipt',source=source,scene_generation=generation,**data)
            if self.logger:self.logger.info('[DIAGNOSTIC_RECEIPT] %s',json.dumps(event,ensure_ascii=False,separators=(',',':')))

    @staticmethod
    def _currency_check(before,after,price,free,status):
        valid=all(isinstance(v,int) and not isinstance(v,bool) and v>=0 for v in (before,after,price))
        verified=None;reason='pending' if status==0 else 'operation_not_successful' if not isinstance(status,int) or status<0 else 'balance_or_price_unavailable'
        expected=0 if free else price
        if isinstance(status,int) and status>0 and valid:
            verified=before-after==expected;reason='balance_delta_matches' if verified else 'balance_delta_mismatch'
        return dict(level='currency_delta',verified=verified,reason=reason,expected_spend=expected if valid else None,
                    actual_spend=before-after if valid else None,fulfillment_verified=None,
                    source='native_transaction_receipt',notes='Balance change only; does not verify delivery, recruitment or network peers.')

    def resource_receipt(self,result,generation=None):
        before,after,amount=(result.get(k) for k in ('before','after','amount'))
        valid=all(isinstance(v,int) and not isinstance(v,bool) and v>=0 for v in (before,after,amount))
        currency=result.get('currency');player=result.get('player')
        evidence=dict(level='currency_delta',verified=after-before==amount if valid else None,
            reason='balance_delta_matches' if valid and after-before==amount else 'balance_delta_mismatch' if valid else 'balance_unavailable',
            expected_gain=amount,actual_gain=after-before if valid else None,source='existing_resource_grant_reads',
            network_verified=None,sync=result.get('sync'))
        with self.lock:
            currency_key=currency if currency in (0,1) else 'unknown';player_key=player if player in (1,2) else None
            self.currency_evidence[f'grant:{currency_key}:P{player_key}']=dict(time=utc_now(),**evidence)
            self.event('resource_receipt',currency=currency,player=player,scene_generation=generation,evidence=evidence)

    @staticmethod
    def _points(values):
        if not values:return dict(count=0,median_ms=None,p95_ms=None,max_ms=None)
        rows=sorted(values);n=len(rows)
        return dict(count=n,median_ms=round((rows[(n-1)//2]+rows[n//2])/2,3),p95_ms=rows[max(0,math.ceil(n*.95)-1)],max_ms=rows[-1])

    def exception(self,code,exc_info,logger):
        kind,error,tb=exc_info
        if kind is None or issubclass(kind,(KeyboardInterrupt,SystemExit)):return
        now=self.clock()
        with self.lock:
            self.failure_counts[code]=self.failure_counts.get(code,0)+1
            if now<self.error_due.get(code,0):
                self.error_suppressed[code]=self.error_suppressed.get(code,0)+1;return
            self.error_due[code]=now+5.
            suppressed=self.error_suppressed.pop(code,0)
            # No locals, stack argument values, environment dump or screenshots.
            frames=[dict(file=PurePath(frame.filename).name,line=frame.lineno,function=frame.name)
                    for frame in traceback.extract_tb(tb)[-12:]]
            value=dict(code=code,error_type=kind.__name__,message=str(error)[:1200],frames=frames,suppressed=suppressed)
            self.failures.append(self.event('exception',**value))
        logger.error('[%s] error=%s suppressed=%d',code,kind.__name__,suppressed,exc_info=exc_info)

    def export(self,details=False):
        with self.lock:
            result=dict(schema=4,source='cached_runtime_only',created_at=utc_now(),started_at=self.started,
                phase=self.phase,phase_at=self.phase_at,last_connected=self.last_connected,
                last_gameplay=self.last_gameplay,last_active_features=self.last_active_features,
                feature_history=self.feature_history,performance=self.perf,failure_counts=self.failure_counts,
                error_suppressed=self.error_suppressed,
                last_sampling=self.last_sampling,last_gameplay_age_s=round(max(0.,self.clock()-self.last_gameplay_mono),3) if self.last_gameplay_mono is not None else None,
                sampled_performance=dict(scope='Up to 120 cached observations at 1Hz, not game FPS or per-frame percentiles.',
                    scan=self._points(self.scan_points),render=self._points(self.render_points)),
                details_included=bool(details),event_sequence=self.sequence)
            result.update(last_process_detection=self.last_process_detection,last_attach_failure=self.last_attach_failure,
                last_disconnection=self.last_disconnection,last_scene_change=self.last_scene_change,last_reset=self.last_reset,
                observation_valid=self.observation_valid,observed_scope=self.observed_scope,
                currency_evidence=self.currency_evidence,diagnostic_health=self.diagnostic_health,
                last_process_end=self.last_process_end,
                last_native_failure={key:self.native_failures[-1].get(key) for key in ('sequence','time','feature_id','requested','reason','reason_attributed_to_request')} if self.native_failures else None,
                measured_scans=self.scan_metrics.export(),
                event_retention=dict(general=96,lifecycle=32,features=96,exceptions=12,native_failures=8,native_failure_captures=4,counts=dict(self.event_counts)))
            if self.connection_checks:
                row=self.connection_checks[-1]
                result['last_connection_check']={key:row.get(key) for key in
                    ('time','process_generation','stage','result','error_code','verified','steam_build','official_rule')}
            if self.movement_checks:
                row=self.movement_checks[-1];movement=row['report']
                result['last_movement_check']={key:row.get(key) for key in ('time','process_generation','scene_generation')}
                result['last_movement_check'].update(requested=movement.get('requested'),accepted=movement.get('accepted'),
                    coop_enabled=movement.get('coop_enabled'),players=[{'player':p['player'],'state':p['state']} for p in movement.get('players',())])
            if self.resource_attempts:
                row=self.resource_attempts[-1];attempt=row['report']
                result['last_resource_attempt']={key:row.get(key) for key in ('time','process_generation','scene_generation')}
                result['last_resource_attempt'].update({key:attempt.get(key) for key in
                    ('action','currency','amount','phase','native_phase','result','balance_delta','sync_call')})
            if details:result.update(events=list(self.events),failures=list(self.failures),recent_timeline=list(self.timeline),issue_mark=self.issue_mark,
                lifecycle_events=list(self.lifecycle_events),feature_events=list(self.feature_events),native_failures=list(self.native_failures),
                native_failure_captures=list(self.native_failure_captures),connection_checks=list(self.connection_checks),
                movement_checks=list(self.movement_checks),resource_attempts=list(self.resource_attempts))
            return deepcopy(result)

def record_runtime_sample(owner,ready,status,now):
    try:
        value=getattr(owner.hooker,'_runtime_diagnostics',None)
        if value:value.sample(owner,ready,status,now)
    except Exception as error:
        # Evidence collection can never stop protection, rendering or accounting.
        record_diagnostic_failure(owner.hooker,'sample',error)


def record_diagnostic_failure(game,operation,error):
    try:
        diary=getattr(game,'_runtime_diagnostics',None)
        if diary:diary.diagnostic_problem(operation,error)
    except Exception:pass


def record_diagnostic_event(game,kind,*args):
    try:
        diary=getattr(game,'_runtime_diagnostics',None)
        if diary:getattr(diary,kind)(*args)
    except Exception as error:record_diagnostic_failure(game,kind,error)


def record_hud_scan(game,elapsed):
    try:
        diary=getattr(game,'_runtime_diagnostics',None)
        if diary:diary.scan_metrics.add(elapsed,getattr(game,'_hud_scan_budget_ms',None),
            (getattr(game,'pid',None),getattr(game,'_process_generation',0)))
    except Exception as error:record_diagnostic_failure(game,'scan_metric',error)


def record_resource_result(game,result):
    try:record_diagnostic_event(game,'resource_receipt',result,getattr(game,'_scene_generation',0))
    except Exception as error:record_diagnostic_failure(game,'resource_receipt',error)


def record_feature_intent(game,key,requested,origin):
    try:record_diagnostic_event(game,'intent',key,requested,origin,getattr(game,'_scene_generation',0))
    except Exception as error:record_diagnostic_failure(game,'intent',error)


def connection_notice(game):
    """Describe the observed disconnect without claiming an unobserved exit."""
    diary=getattr(game,'_runtime_diagnostics',None)
    reason=((getattr(diary,'last_disconnection',None) or {}).get('reason') if diary else None)
    if reason=='process_not_detected':return '本轮未检测到游戏进程，已断开连接；进入待机监听。'
    if reason=='reattach_preparation':return '游戏连接已中断，正在尝试重新连接。'
    if reason=='save_transition':return '切档清理已断开游戏连接，等待新地图。'
    return '游戏连接已断开，进入待机监听。'

def record_feature_result(game,code,requested,success,generation):
    try:
        value=getattr(game,'_runtime_diagnostics',None)
        if value:value.feature(code,requested,success,generation)
    except Exception as error:record_diagnostic_failure(game,'feature_result',error)

def record_observed_features(game,states,unknown=()):
    try:
        value=getattr(game,'_runtime_diagnostics',None)
        if value:value.observe(states,unknown,dict(process_generation=getattr(game,'_process_generation',0),scene_generation=getattr(game,'_scene_generation',0)))
    except Exception as error:record_diagnostic_failure(game,'observe',error)

def record_lifecycle(game,phase,core_status='',version=None,reason=None,was_attached=False):
    try:
        value=getattr(game,'_runtime_diagnostics',None)
        if not value:return
        if phase=='connected':value.attached(core_status,version,getattr(game,'_process_generation',0))
        elif phase=='disconnected':value.disconnected(reason,was_attached)
        else:value.set_phase(phase,reason)
    except Exception as error:record_diagnostic_failure(game,'lifecycle',error)

def record_ui_notice(game,message):
    try:
        value=getattr(game,'_runtime_diagnostics',None)
        if value:value.event('ui_notice',message=str(message)[:768])
    except Exception:pass

def record_exception(game,logger,code,exc_info=None):
    info=exc_info or sys.exc_info()
    try:
        diary=getattr(game,'_runtime_diagnostics',None)
        if diary:diary.exception(code,info,logger)
        else:logger.error('[%s]',code,exc_info=info)
    except Exception:pass


def record_receipt(game,source,result):
    try:
        diary=getattr(game,'_runtime_diagnostics',None)
        if diary:diary.receipt(source,result,getattr(game,'_scene_generation',0))
    except Exception:pass


def record_map_teleport(game,stage,label,x=None,success=None,error=None):
    """User actions only; retain before-call evidence if the game exits mid-call."""
    try:
        diary=getattr(game,'_runtime_diagnostics',None)
        if diary:diary.event('map_teleport',stage=stage,label=str(label)[:80],x=x,
            success=success,error=str(error or '')[:240],scene_generation=getattr(game,'_scene_generation',0))
    except Exception:pass

def install_exception_logging(root,game,logger):
    """Installed only by the actual GUI, never at module import or in workers."""
    previous=(sys.excepthook,threading.excepthook,root.report_callback_exception)
    def main(kind,error,tb):
        record_exception(game,logger,'UNCAUGHT_EXCEPTION',(kind,error,tb))
        if getattr(sys.stderr,'write',None) and not getattr(previous[0],'_kingdom_early_hook',False):previous[0](kind,error,tb)
    def worker(args):
        record_exception(game,logger,'THREAD_EXCEPTION',(args.exc_type,args.exc_value,args.exc_traceback))
        if getattr(sys.stderr,'write',None) and not getattr(previous[1],'_kingdom_early_hook',False):previous[1](args)
    def callback(kind,error,tb):
        record_exception(game,logger,'TK_CALLBACK_FAILED',(kind,error,tb))
        if getattr(sys.stderr,'write',None) and not getattr(previous[2],'_kingdom_early_hook',False):previous[2](kind,error,tb)
    sys.excepthook=main;threading.excepthook=worker;root.report_callback_exception=callback
    def restore():
        if sys.excepthook is main:sys.excepthook=previous[0]
        if threading.excepthook is worker:threading.excepthook=previous[1]
        if root.report_callback_exception is callback:root.report_callback_exception=previous[2]
    if hasattr(root,'bind'):
        root.bind('<Destroy>',lambda event:restore() if event.widget is root else None,add='+')
    return restore

def cached_engine_report(owner):
    # Keep the report field stable for older feedback readers. This is current
    # architecture metadata, not a probe of retired components or their files.
    return {'mode':'external','architecture':'standalone','pending':None,
            'configuration_warning':'','unity_base_libraries':{'status':'not_required',
            'source':'standalone_architecture'}}


def cached_game_version(owner):
    version=getattr(owner,'detected_game_version',None)
    if version:return version,'ui_cached'
    game=owner.hooker
    for report in (getattr(game,'fingerprint_report',None),getattr(getattr(game,'fingerprint_collector',None),'last_report',None)):
        if isinstance(report,dict) and report.get('game_version'):return report['game_version'],'last_fingerprint'
    diary=getattr(game,'_runtime_diagnostics',None)
    if diary:
        with diary.lock:
            value=(diary.last_connected or {}).get('game_version')
        if value:return value,'last_successful_connection'
    return None,'unavailable'
