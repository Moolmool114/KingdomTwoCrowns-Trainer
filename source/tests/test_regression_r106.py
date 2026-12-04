"""Version, error paths and retained HUD pixel equivalence. No game attach."""
import ast
import copy
import importlib.machinery
import json
import logging
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from unittest.mock import Mock,patch
import pytest
from startup_agreement import AgreementDialog
from consent_records import ConsentStore
from hud_support import RetainedHUDCanvas
from test_split_hud import overlay,tk_root

ROOT=Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('initial',[-9.8765,-10.125,100.7654321])
def test_real_overlay_full_and_fast_paths_share_absolute_camera_pixels(initial,overlay):
    from test_split_hud import snapshot
    data=snapshot()
    for view in data['views']:
        for key in ('cam_x','cam_min_x','cam_max_x'):view[key]+=initial
    overlay.update_overlay(data,{})
    for frame in range(1,22):
        moved=copy.deepcopy(data)
        for view,direction in zip(moved['views'],(1,-1)):
            for key in ('cam_x','cam_min_x','cam_max_x'):view[key]+=direction*frame*.0037
        overlay.follow_projection(moved)
        before={p:{i:(c.coords(i),c.bbox(i)) for i in c.find_withtag('__hud_world')
                    if c.itemcget(i,'state')!='hidden'} for p,c in overlay._split_canvases.items()}
        overlay.update_overlay(moved,{})
        for p,c in overlay._split_canvases.items():
            for i,(coords,box) in before[p].items():
                assert c.coords(i)==pytest.approx(coords,abs=1e-8)
                assert c.bbox(i)==box

def test_export_failure_displays_status_without_acceptance(ui_root,tmp_path):
    d=AgreementDialog(ui_root,{},lambda _:None,lambda:{},lambda *a:None,lambda:None,lambda:None,
                      store=ConsentStore(tmp_path/'receipts'))
    d.show((800,600))
    try:
        with patch('startup_agreement.filedialog.asksaveasfilename',return_value=str(tmp_path/'export.zip')), \
             patch('startup_agreement.export_bundle',side_effect=OSError('injected output failure')):
            d.export()
        ui_root.update()
        assert d.message.get()=='导出未完成，请重新选择保存位置'
        assert d.status.winfo_ismapped() and not d.accepted and not d.closed
        assert d.status.master is d.actions.master
        assert not (tmp_path/'receipts').exists()
    finally:d.close()

@pytest.mark.parametrize('origin',[100.25,100.75,-10.25])
@pytest.mark.parametrize('offset',[.4,-.4,11.5,-18.5])
def test_retained_scroll_and_full_redraw_have_identical_pixel_bounds(ui_root,origin,offset):
    c=RetainedHUDCanvas(ui_root)
    try:
        c.begin_frame();c.world_group(True)
        item=c.create_rectangle(origin,80,origin+70,88,fill='green',outline='')
        c.world_group(False);fixed=c.create_text(600,400,text='Map / Stamina');c.end_frame()
        assert c.scroll_world(offset)
        fast=(c.coords(item),c.bbox(item))
        c.begin_frame();c.world_group(True)
        assert c.create_rectangle(origin+offset,80,origin+70+offset,88,fill='green',outline='')==item
        c.world_group(False);c.create_text(600,400,text='Map / Stamina');c.end_frame()
        assert c.coords(item)==fast[0] and c.bbox(item)==fast[1]
        assert c.coords(fixed)==[600,400]
    finally:c.destroy()

def test_real_entry_announces_current_identity_before_optional_ui_imports(tmp_path):
    # Execute just the real entry prefix. It contains the same early logger
    # setup as the app, without importing UI, loading a core or running workers.
    source=(ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8-sig')
    from release_version import display_version
    identity={n.targets[0].id:ast.literal_eval(n.value) for n in ast.parse(source).body
              if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)
              and n.targets[0].id in ('APP_VERSION','BUILD_ID')}
    expected=display_version(identity['APP_VERSION'],identity['BUILD_ID'])
    prefix=source.split('from workshop_runtime import',1)[0]
    runner=tmp_path/'prefix.py'
    runner.write_text('import os,sys\nsys.path.insert(0,'+repr(str(ROOT))+')\nos.environ["KINGDOM_LOG_DIR"]='+repr(str(tmp_path/'logs'))+'\n'+
        prefix+'\nprint(APP_DISPLAY_VERSION,BUILD_ID)\n',encoding='utf-8')
    result=subprocess.run([sys.executable,str(runner)],capture_output=True,text=True,timeout=20)
    assert result.returncode==0,result.stderr
    assert expected in result.stdout and identity['BUILD_ID'] in result.stdout
    logs=list((tmp_path/'logs/sessions').glob('*.log'))
    beginnings=[line for p in logs for line in p.read_text(encoding='utf-8').splitlines() if '[SESSION_BEGIN]' in line]
    assert len(beginnings)==1
    assert 'version='+expected in beginnings[0] and 'build='+identity['BUILD_ID'] in beginnings[0]
