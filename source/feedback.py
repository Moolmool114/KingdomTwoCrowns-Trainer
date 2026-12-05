"""Local feedback preparation. GitHub submission is completed by the player."""
from crownwatch_ui.dialogs import (button as desktop_button, checkbutton as desktop_checkbutton,
                                   radiobutton as desktop_radiobutton, menubutton as desktop_menubutton)
import atexit
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime,timezone
import os
from pathlib import Path
import platform
import queue
import re
import shutil
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
import webbrowser
import zipfile
from request_guard import RequestGuard
from release_version import display_version
from runtime_diagnostics import cached_engine_report,cached_game_version
from diagnostic_report import feedback_summary,render_summary,system_description

REPOSITORY='https://github.com/Moolmool114/KingdomTwoCrowns-Trainer'
ANONYMOUS_FORM='https://tally.so/r/XxVDM4'
ANONYMOUS_PACKAGE_LIMIT=9*1024*1024
RATING_CATEGORY='使用体验 / 评分与意见'
CLAIM_CODES_PAUSED = True
_CLAIM_VERIFIER_LINE = re.compile(r'(?im)^[ \t]*认领校验[：:][ \t]*[a-f0-9]{64}[ \t]*(?:\r?\n|$)')
_fingerprint_cache={}
CATEGORIES={
    '启动与游戏连接':('软件无法启动','检测不到游戏','进程读写或权限错误','不同游戏版本兼容'),
    '金币、宝石与国库':('撒币或免费消费','钱袋溢出与补给','居民存钱与国库余额','宝石消费或显示'),
    '建造与防护':('快速建造与自动建造','城墙或建筑耐久','子民、骑士伤害保护','城墙摧毁提示'),
    '坐骑与随行伙伴':('坐骑体力或技能','猎犬与狼崽防盗','隐士保护','坐骑或伙伴识别'),
    '传送与位置':('地点与按钮不对应','传送后人物或镜头异常','传送重置与落地','地图地点缺失'),
    '小地图与时钟':('像素全景或地点图鉴','实景缩略图采集','文字地图或地点名称','游戏时钟与日期'),
    '血条与统计 HUD':('血条合并或文字重叠','屏幕边缘位置偏移','NPC 名称或颜色','首领血条与人口统计'),
    '性能与窗口显示':('游戏或 HUD 卡顿','页面滚动或窗口缩放','高占用与刷新率','透明度、置顶或多屏'),
    '速度与快捷键':('君主或 NPC 速度','快捷键冲突或失效','滑条显示与滚轮','按键状态与开关提示','自定义轮盘'),
    '开发者工坊':('按钮或开关没有效果','开关状态不同步','首次提醒或高危遮罩','原生调试功能异常'),
    '战役与挑战岛':('战役专属功能','恐怖岛','骷髅岛或瘟疫岛','贸易商路或失落海岛'),
    '存档、崩溃与其他':('切换或加载存档闪退','正常游玩中崩溃','更新、签名或误报','其他问题或新功能建议'),
}
CATEGORIES['金币、宝石与国库']+=('钱袋容量无限与财政官返币','国库补给与溢出存回','加金币与加宝石','免费消费的宝石门槛')
CATEGORIES['建造与防护']+=('建筑降级与隐士改造塔','快速投币','投石车无误伤','长矛、忍者与狂战士耐久')
CATEGORIES['小地图与时钟']+=('防剧透与静止收起','0级建筑与树木显隐','工匠与农夫位置标记','组合地点列表与传送','等级颜色与工具库存','季节与血月提示','地图总开关与平移')
CATEGORIES['血条与统计 HUD']+=('血条、耐久条跟随镜头','上下分屏与恢复单人','HUD布局编辑与屏幕缩放','暂停时HUD避让')
CATEGORIES['子民、招募与工具']=('难民生成速度','远程招募流民营','远程招募居民屋','远程购买弓、锤、农具与面包','弓箭手不排队','工匠不怕怪物','砍树保留营地')
CATEGORIES['岛屿情报与预警']=('施工进度条与施工清单','设施搜索与定位','设施详情与Ctrl+I','农庄与马厩数量上限','敌群分型与出生位置','前沿预警与预警波','左右防线与经营信息','坐骑技能状态')
CATEGORIES['战报、驻军与祝福']=('战报结算与敌群撤退','战报内容与损失统计','战报按钮、翻页与保留','逐墙驻军详情','祝福与沙漏状态条及面板')
CATEGORIES['存档回档与功能记忆']=('存档回档箱','跨岛历史档案','切档保护提示','全局与分存档记忆','营地功能的独立记忆','恢复首次打开与出厂设置')
CATEGORIES['软件界面与反馈']=('中文与英文界面','检查更新与R版本号','问题反馈与诊断附件','认领码与反馈进展','首次提示与使用评价')


def data_directory():
    from installation_profile import data_directory as profile_data_directory
    return profile_data_directory()


def redact(text, private_paths=()):
    text=str(text)
    if CLAIM_CODES_PAUSED:
        text = _CLAIM_VERIFIER_LINE.sub('', text)
    text=re.sub(r'(?i)\bKTF-(?:[A-F0-9]{4}-){8}[A-F0-9]{4}\b','[认领码已隐藏]',text)
    accounts=[name.strip() for name in re.findall(r'(?im)Logged in as\s*:\s*([^\r\n]{3,80})',text)]
    # Match paths as plain text, repr, or nested JSON without unescaping the
    # surrounding technical message. A separator may have any escape depth.
    separator=r'(?:\\+|/)'
    for path in sorted((str(p) for p in private_paths if p),key=len,reverse=True):
        parts=re.split(r'[\\/]+',path.rstrip('\\/'))
        pattern=separator.join(re.escape(part) for part in parts)
        if pattern:text=re.sub(pattern,'[本地目录]',text,flags=re.I)
    # Keep filenames and technical errors, remove Windows account names/credentials.
    text=re.sub(r'(?i)([A-Z]:'+separator+r'Users'+separator+r')[^\\/\r\n"<>]+?(?='+separator+r'|[\r\n"<>]|$)',r'\1[用户]',text)
    text=re.sub(r'(?i)(Authorization\s*[:=]\s*)(?:Bearer|token)\s+[^\s,;]+',r'\1[已隐藏]',text)
    text=re.sub(r'\b(?:gh[pousr]_[A-Za-z0-9_]{12,}|github_pat_[A-Za-z0-9_]{12,})\b','[已隐藏凭据]',text)
    text=re.sub(r'(?i)([?&](?:token|access_token|password|secret|key)=)[^&\s]+',r'\1[已隐藏]',text)
    text=re.sub(r'(?is)-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----','[已隐藏私钥]',text)
    text=re.sub(r'(?i)([A-Z]:'+separator+r'Documents and Settings'+separator+r')[^\\/\r\n"<>]+?(?='+separator+r'|[\r\n"<>]|$)',r'\1[用户]',text)
    text=re.sub(r'(?i)(Steam(?:ID|Id|_id)\s*[:=]\s*)\d{15,20}',r'\1[已隐藏账号]',text)
    text=re.sub(r'(?i)(Logged in as\s*:\s*)[^\r\n]+',r'\1[已隐藏账号]',text)
    text=re.sub(r'(?i)(Bearer\s+)[A-Za-z0-9._~+/-]{12,}',r'\1[已隐藏]',text)
    text=re.sub(r'''(?i)(\b(?:access_token|refresh_token|api_key|password|passwd|client_secret|authorization)(?:\\*["'])?\s*[:=]\s*)(?:(?P<quote>\\*["']).*?(?<!\\)(?P=quote)|[^\s,;}\]]+)''',r'\1[已隐藏]',text)
    for name in accounts:
        text=re.sub(r'(?i)(?<!\w)'+re.escape(name)+r'(?!\w)','[已隐藏账号]',text)
    return text


def redact_context(value,private_paths=()):
    if isinstance(value,dict):
        return {str(key):('[已隐藏]' if re.search(r'(?i)token|password|passwd|secret|authorization|api[_-]?key',str(key)) else
                         redact_context(item,private_paths)) for key,item in value.items()}
    if isinstance(value,(tuple,list)):
        return [redact_context(item,private_paths) for item in value]
    return redact(value,private_paths) if isinstance(value,str) else value


def file_fingerprints(paths):
    result={}
    for path in paths:
        path=Path(path)
        if path.name not in ('KingdomTwoCrowns.exe','GameAssembly.dll','trainer_core.dll'):continue
        try:
            stat=path.stat();key=(str(path),stat.st_size,stat.st_mtime_ns)
            value=_fingerprint_cache.get(key)
            if value is None:
                digest=hashlib.sha256()
                with path.open('rb') as handle:
                    for block in iter(lambda:handle.read(1024*1024),b''):digest.update(block)
                after=path.stat()
                if (stat.st_size,stat.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
                    result[path.name]={'status':'文件正在更新，未记录指纹'};continue
                value={'size':stat.st_size,'sha256':digest.hexdigest()}
                if len(_fingerprint_cache)>=24:_fingerprint_cache.clear()
                _fingerprint_cache[key]=value
            result[path.name]=value
        except OSError:result[path.name]={'status':'不存在或暂不可读取'}
    return result


def feedback_log_files(session_file,log_file):
    """Resolve only known logs on explicit export; newest session is not a crash proof."""
    paths=[]
    if session_file:
        current=Path(session_file);paths.extend((current,Path(str(current)+'.1')))
        previous=[]
        for entry in current.parent.glob('*.log'):
            if entry==current:continue
            try:previous.append((entry.stat().st_mtime_ns,entry))
            except OSError:continue
        if previous:paths.append(max(previous,key=lambda row:row[0])[1])
    if log_file:paths.extend((Path(log_file),Path(str(log_file)+'.1')))
    # The early bootstrap owns separate error/fatal streams for this exact session.
    for value in (session_file,log_file):
        if value:
            current=Path(value)
            paths.extend((current.with_name(current.stem+'.errors.log'),current.with_name(current.stem+'.fatal.log')))
    return tuple(dict.fromkeys(path for path in paths if path.is_file()))[:8]


def known_game_logs(game_folder=None,profile=None):
    profile=Path(profile) if profile else Path(os.environ.get('USERPROFILE',str(Path.home())))
    folder=profile/'AppData/LocalLow/noio/KingdomTwoCrowns'
    paths=[folder/'Player.log',folder/'Player-prev.log']
    if game_folder:paths.append(Path(game_folder)/'BepInEx/LogOutput.log')
    return tuple(paths)


def bounded_log(path,limit=512*1024):
    """Keep startup plus recent events, at most 512 KiB from each source."""
    with path.open('rb') as handle:
        stat=os.fstat(handle.fileno());size=stat.st_size
        if size<=limit:
            data=handle.read(limit);segments=[[0,len(data)]]
        else:
            head=handle.read(limit//16);start=max(len(head),size-(limit-len(head)))
            handle.seek(start);tail=handle.read(limit-len(head))
            data=head+b'\n\n[... earlier log content omitted; startup and recent events retained ...]\n\n'+tail
            segments=[[0,len(head)],[start,start+len(tail)]]
        after=os.fstat(handle.fileno())
    return data.decode('utf-8',errors='replace'),dict(source_bytes=size,truncated=size>limit,segments=segments,
        modified_at=datetime.fromtimestamp(stat.st_mtime,timezone.utc).isoformat(timespec='milliseconds'),
        source_bytes_at_end=after.st_size,changed_during_read=(stat.st_size,stat.st_mtime_ns)!=(after.st_size,after.st_mtime_ns))


def context_cache_key(context):
    diary=context.get('_runtime_diagnostics')
    return repr((context.get('build'),context.get('game_version'),context.get('connected'),
                 context.get('scene_generation'),context.get('features'),getattr(diary,'sequence',None),context.get('incident')))


def configure_session_log(logger,log_dir,version,build):
    from logging_setup import configure_session_log as configure
    return configure(logger,log_dir,version,build)


class FeedbackStore:
    def __init__(self,directory=None):
        self.directory=Path(directory) if directory else data_directory()
        self.directory.mkdir(parents=True,exist_ok=True)
        self.reports=self.directory/'feedback';self.reports.mkdir(exist_ok=True)
        self.identity_path=self.directory/'identity.json'
        self.device_id=self._identity()

    def _identity(self):
        try:
            device=json.loads(self.identity_path.read_text(encoding='utf-8'))['device_id']
            if not device.startswith('KTC-'):raise ValueError('无效编号')
            uuid.UUID(device.removeprefix('KTC-'))
            return device
        except (OSError,ValueError,KeyError,TypeError):
            return self.reset_identity()

    def reset_identity(self):
        device='KTC-'+str(uuid.uuid4())
        temporary=self.identity_path.with_suffix('.tmp')
        temporary.write_text(json.dumps({'device_id':device,'created':time.strftime('%Y-%m-%d %H:%M:%S')},ensure_ascii=False),encoding='utf-8')
        temporary.replace(self.identity_path);self.device_id=device
        return device

    def prepare(self,*,kind,category,title,description,context,screenshots=(),log_files=(),include_device=True,include_logs=True,include_fingerprint=True,private_paths=(),include_claim=False):
        valid_rating=kind=='使用评价' and category==RATING_CATEGORY
        if not valid_rating and (kind not in ('问题反馈','功能建议') or category not in {a+' / '+b for a,sub in CATEGORIES.items() for b in sub}):
            raise ValueError('请选择问题分类')
        if not title.strip() or not description.strip(): raise ValueError('请填写标题和问题描述')
        if len(title)>100 or len(description)>12000: raise ValueError('标题最多 100 字，描述最多 12000 字')
        if len(screenshots)>4: raise ValueError('最多添加 4 张截图')
        report_id='FB-'+time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]
        folder=self.reports/report_id;folder.mkdir()
        metadata={'report_id':report_id,'kind':kind,'category':category,'title':redact(title,private_paths),
                  'description':redact(description,private_paths),'created':time.strftime('%Y-%m-%d %H:%M:%S'),
                  'device_id':self.device_id if include_device else '未提供','status':'prepared','issue_url':''}
        if include_claim and not CLAIM_CODES_PAUSED:
            from feedback_claim import generate_claim
            metadata['claim_code'],metadata['claim_verifier']=generate_claim()
        context=dict(context)
        environment=context.pop('_diagnostic_environment',None)
        capture=context.pop('_game_capture',None)
        support=context.pop('_support_capture',None)
        compatibility_probe = context.pop('_compatibility_probe', None)
        game_logs=context.pop('_game_log_files',())
        for name,collector in (('environment',environment),('manual_game_capture',capture),('support_diagnostics',support)):
            if include_logs and collector:
                try:context[name]=collector()
                except Exception as error:context[name]={'status':'unavailable','error_type':type(error).__name__}
        diary=context.pop('_runtime_diagnostics',None)
        if diary is not None:context['runtime_diagnostics']=diary.export(details=include_logs)
        fingerprints=context.pop('_fingerprint_files',())
        fingerprint=context.pop('_game_fingerprint',None)
        if include_fingerprint:
            if compatibility_probe:
                try:
                    context['compatibility'], observed = compatibility_probe()
                    fingerprint = observed
                    if fingerprint and fingerprint.get('game_version'):
                        version_check = next(check for check in context['compatibility']['checks'] if check['id'] == 'game_build')
                        context['game_version'] = fingerprint['game_version']
                        context['game_version_source'] = version_check['source']
                except (OSError, ValueError, RuntimeError) as error:
                    context['compatibility'] = {'schema': 1, 'status': 'unavailable', 'error_type': type(error).__name__}
            if fingerprint:context['game_fingerprint']=fingerprint
            elif fingerprints:context['file_fingerprints']=file_fingerprints(fingerprints)
        safe_context=redact_context(context,private_paths)
        safe_context['trainer_version']=display_version(safe_context.get('trainer_version',''),safe_context.get('build','')) or safe_context.get('trainer_version','未提供')
        safe_context['report_input']={'title':metadata['title'],'description':metadata['description'],'source':'submitted_feedback_form'}
        if 'usage_rating' in safe_context:
            safe_context['usage_rating']=dict(safe_context['usage_rating'],source='review_form_at_prepare' if valid_rating else 'initial_rating_choice',
                submitted_description=metadata['description'])
        safe_context['diagnostic_summary']=feedback_summary(safe_context)
        summary_text=render_summary(safe_context['diagnostic_summary'])
        metadata['trainer_version']=safe_context.get('trainer_version','未提供')
        metadata['game_version']=safe_context.get('game_version') or '未检测到'
        body=(f'# {metadata["kind"]}：{metadata["title"]}\n\n'
              f'- 分类：{category}\n- 报告编号：{report_id}\n- 匿名设备编号：{metadata["device_id"]}\n'
              f'- 时间：{metadata["created"]}\n\n## {"评价内容" if valid_rating else "问题描述"}\n\n{metadata["description"]}\n\n'+
              summary_text.replace('# 诊断摘要','## 诊断摘要',1)+'\n'+
              f'## 运行信息\n\n```json\n{json.dumps(safe_context,ensure_ascii=False,indent=2)}\n```\n\n'
              '请在免账号反馈页面检查内容，上传本反馈包，再点击提交。也可通过GitHub自行提交。\n'
              '匿名设备编号用于关联报告；请保存报告编号，回复邮箱可以不填。\n')
        if metadata.get('claim_verifier'):
            body='认领校验：'+metadata['claim_verifier']+'\n'+body
        zip_path=folder/(report_id+'.zip')
        manifest=dict(schema=2,report_id=report_id,trainer_version=metadata['trainer_version'],
            selection=dict(logs=bool(include_logs),fingerprint=bool(include_fingerprint),screenshots=len(screenshots)),
            collection=dict(logs='not_selected' if not include_logs else 'no_readable_logs',game_logs='not_selected' if not include_logs else 'no_readable_logs',
                            fingerprint='not_selected' if not include_fingerprint else 'cached_report' if fingerprint else 'file_fingerprints' if fingerprints else 'not_available',
                            failure_evidence='not_selected' if not include_logs else 'cached_incidents' if diary is not None else 'no_runtime_diary',
                            support_diagnostics='not_selected' if not include_logs else 'included' if support else 'collector_not_available'),
            log_sources=[],entries=[],privacy='User-selected attachments only; no saves, screenshots taken by the program, hardware IDs or credentials.')
        if compatibility_probe:
            manifest['selection']['compatibility'] = bool(include_fingerprint)
            snapshot = safe_context.get('compatibility')
            manifest['collection']['compatibility'] = snapshot.get('status', 'captured') if snapshot else 'not_selected'
        with zipfile.ZipFile(zip_path.with_suffix('.tmp'),'w',compression=zipfile.ZIP_DEFLATED) as archive:
            def add(name,payload):
                value=payload.encode('utf-8') if isinstance(payload,str) else payload
                archive.writestr(name,value)
                manifest['entries'].append(dict(name=name,bytes=len(value),sha256=hashlib.sha256(value).hexdigest()))
            add('问题描述.md',body)
            add('运行信息.json',json.dumps(safe_context,ensure_ascii=False,indent=2))
            add('诊断摘要.md',summary_text)
            if include_fingerprint and safe_context.get('compatibility'):
                add('兼容性检查.json', json.dumps(safe_context['compatibility'], ensure_ascii=False, indent=2))
            if include_fingerprint and fingerprint:
                add('游戏指纹.json',json.dumps(redact_context(fingerprint,private_paths),ensure_ascii=False,indent=2))
            add('提交说明.txt','1. 打开 https://tally.so/r/XxVDM4 ，无需注册或登录。\n2. 检查已填好的标题与正文，上传本压缩包（单文件不超过10MB）。\n3. 点击网页提交按钮，看到完成提示才表示提交成功。\n网络不通时保留此包，恢复后再提交。\n本包只含描述、运行信息、选择的截图和脱敏日志，不含存档、程序源码或密钥。\n实际包含的文件、缺失原因及日志截取范围见附件清单.json。')
            if include_logs:
                candidates=log_files() if callable(log_files) else log_files
                games=game_logs() if callable(game_logs) else game_logs
                sources=[('software',path,512*1024) for path in candidates[:4]]+[('game',path,192*1024) for path in games[:3]]
                for i,(origin,path,limit) in enumerate(sources):
                    path=Path(path)
                    source=dict(name=redact(path.name,private_paths),origin=origin,status='pending')
                    manifest['log_sources'].append(source)
                    if not re.fullmatch(r'[\w.-]+\.log(?:\.\d+)?',path.name):source['status']='unsupported_filename';continue
                    try:
                        content,info=bounded_log(path,limit)
                    except OSError as error:
                        source.update(status='unreadable',error_code=getattr(error,'winerror',None) or error.errno);continue
                    source.update(info,status='included')
                    add(f'{"游戏日志" if origin=="game" else "日志"}/{i+1}-{path.name}.txt',redact(content,private_paths))
                if any(row['status']=='included' for row in manifest['log_sources']):manifest['collection']['logs']='included'
                if any(row['status']=='included' and row['origin']=='game' for row in manifest['log_sources']):manifest['collection']['game_logs']='included'
            if screenshots:
                from PIL import Image
                import io
                for i,path in enumerate(screenshots):
                    path=Path(path)
                    if path.suffix.lower() not in ('.png','.jpg','.jpeg','.webp','.bmp') or path.stat().st_size>20*1024*1024:
                        raise ValueError('截图格式不支持，或单张大于 20 MB')
                    with Image.open(path) as image:
                        if image.width*image.height>25000000: raise ValueError('截图分辨率过大')
                        image.load()
                        # A new RGB raster removes location/camera metadata and source paths.
                        clean=Image.new('RGB',image.size);clean.paste(image.convert('RGB'))
                        clean.thumbnail((2560,1600),Image.Resampling.LANCZOS)
                        output=io.BytesIO();clean.save(output,format='PNG')
                        extension='png'
                        if output.tell()>1536*1024:
                            for quality in (88,80,72,64):
                                output=io.BytesIO();clean.save(output,format='JPEG',quality=quality,optimize=True)
                                if output.tell()<=1536*1024:break
                            if output.tell()>1536*1024:
                                # Preserve every attachment; bound dimensions for the free upload limit.
                                for dimensions in ((1920,1200),(1600,1000)):
                                    clean.thumbnail(dimensions,Image.Resampling.LANCZOS)
                                    output=io.BytesIO();clean.save(output,format='JPEG',quality=80,optimize=True)
                                    if output.tell()<=1536*1024:break
                            if output.tell()>1536*1024:raise ValueError('截图无法压缩，请裁剪后重试')
                            extension='jpg'
                    add(f'截图/截图-{i+1}.{extension}',output.getvalue())
            archive.writestr('附件清单.json',json.dumps(manifest,ensure_ascii=False,indent=2))
        zip_path.with_suffix('.tmp').replace(zip_path)
        (folder/'问题描述.md').write_text(body,encoding='utf-8')
        metadata['package']=zip_path.name
        self._save(folder,metadata)
        return dict(metadata,folder=str(folder),zip_path=str(zip_path),body=body,attachments=manifest['collection'])

    def _save(self,folder,metadata):
        (folder/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')

    def history(self):
        result=[]
        for path in sorted(self.reports.glob('FB-*/metadata.json'),reverse=True)[:100]:
            try:
                item=json.loads(path.read_text(encoding='utf-8'))
                if Path(item['package']).name != item['package']: continue
                result.append(dict(item,folder=str(path.parent),zip_path=str(path.parent/item['package'])))
            except (OSError,ValueError,KeyError,TypeError): pass
        return result

    def record(self,report,status,issue_url=''):
        if status not in ('browser_opened','anonymous_browser_opened','issue_link_added'): raise ValueError('无效状态')
        if issue_url and not re.fullmatch(re.escape(REPOSITORY)+r'/issues/[1-9]\d*',issue_url.strip()):
            raise ValueError('请输入本项目的 GitHub 议题链接')
        folder=Path(report['folder']).resolve()
        if folder.parent != self.reports.resolve(): raise ValueError('无效反馈目录')
        metadata=json.loads((folder/'metadata.json').read_text(encoding='utf-8'))
        metadata.update(status=status,issue_url=issue_url.strip())
        self._save(folder,metadata)


def issue_url(report):
    title=f'[{report["kind"]}][{report["category"].split(" / ")[0]}] {report["title"]}'
    intro=(f'分类：{report["category"]}\n报告编号：{report["report_id"]}\n匿名设备编号：{report["device_id"]}\n'
           f'修改器版本：{report.get("trainer_version","未提供")}\n游戏版本：{report.get("game_version","未检测到")}\n'
           f'反馈包：{report["package"]}\n\n')
    end='\n\n完整说明、日志与截图在本地反馈包中，请拖入此正文后提交。'
    description=report['description']
    while True:
        body=intro+description+end
        url=REPOSITORY+'/issues/new?'+urllib.parse.urlencode({'title':title,'body':body})
        if len(url)<=6000: return url
        description=description[:max(0,len(description)-200)].rstrip()+'\n（较长描述见反馈包）'
        if len(description)<40: return REPOSITORY+'/issues/new?'+urllib.parse.urlencode({'title':title,'body':intro+end})


def anonymous_url(report):
    # Detailed diagnostics and attachments stay in the ZIP, not browser history.
    intro=(f'类型：{report["kind"]}\n分类：{report["category"]}\n报告编号：{report["report_id"]}\n'
           f'匿名编号：{report["device_id"]}\n修改器版本：{report.get("trainer_version","未提供")}\n'
           f'游戏版本：{report.get("game_version","未检测到")}\n反馈包：{report["package"]}\n\n')
    if not CLAIM_CODES_PAUSED and report.get('claim_verifier'):
        intro='认领校验：'+report['claim_verifier']+'\n'+intro
    description=report['description']
    while True:
        tail='\n\n完整描述、运行信息、截图和日志均在反馈包中，请上传该ZIP文件。'
        body=intro+description+tail
        url=ANONYMOUS_FORM+'?'+urllib.parse.urlencode({'report_title':report['title'],'report_body':body})
        if len(url)<=6000:return url
        description=description[:max(0,len(description)-200)]
        if not description:return ANONYMOUS_FORM


def check_anonymous():
    try:
        request=urllib.request.Request(ANONYMOUS_FORM,headers={'User-Agent':'KingdomTrainer-Feedback/3.0'})
        with urllib.request.urlopen(request,timeout=5) as response:return response.status==200
    except (OSError,ValueError):return False


def check_github():
    try:
        request=urllib.request.Request(REPOSITORY+'/issues',headers={'User-Agent':'KingdomTrainer-Feedback/3.0'})
        with urllib.request.urlopen(request,timeout=4) as response:
            return response.status==200
    except Exception:
        return False


class FeedbackWindow:
    def __init__(self,parent,store,context_factory,log_files,private_paths=(),prefill=None):
        import tkinter as tk
        from tkinter import ttk
        from crownwatch_ui.window_registry import new_page, when_opened
        self.tk,self.ttk=tk,ttk
        self.store,self.context_factory=store,context_factory
        self.log_files,self.private_paths=log_files,private_paths
        self.rating_mode=False;self.screenshots=[];self.prepared=None;self.prepared_key=None;self.busy=False;self.closed=False
        self.guard=RequestGuard(store.directory if hasattr(store,'directory') else store.reports.parent)
        self.request_token=None;self.request_key=''
        self.top=new_page(parent);self.top.title('问题反馈与功能建议');self.top.protocol('WM_DELETE_WINDOW',self.close)
        self._pending=queue.SimpleQueue();self._poll_job=None
        when_opened(self.top,lambda:setattr(self,'_poll_job',self.top.after(75,self._poll_ui)))
        from feedback_form_ui import shell
        shell(self)
        self.kind=tk.StringVar(self.top,value='问题反馈');self.group=tk.StringVar(self.top,value='小地图与时钟')
        self.subtype=tk.StringVar(self.top,value=CATEGORIES[self.group.get()][0]);self.title=tk.StringVar(self.top)
        from ui_language import tr
        self.incident_time=tk.StringVar(self.top,value=tr('刚刚'));self.frequency=tk.StringVar(self.top,value='不确定')
        self.with_logs=tk.BooleanVar(self.top,value=True);self.with_device=tk.BooleanVar(self.top,value=True)
        self.with_fingerprint=tk.BooleanVar(self.top,value=True);self.with_claim=tk.BooleanVar(self.top,value=False)
        if prefill and prefill.get('rating'):self.prefill(prefill)
        else:
            self.first_page()
            if prefill:self.prefill(prefill)

    def close(self):
        if self.closed:return
        self.closed=True
        self._release_request()
        if getattr(self,'_query_trace',None):
            self.query.trace_remove('write',self._query_trace);self._query_trace=None
        if self._poll_job is not None:self.top.after_cancel(self._poll_job)
        self.top.destroy()

    def prefill(self,value):
        """Ratings reuse the normal offline/Tally flow and its request guard."""
        if value.get('rating'):
            self.rating_page(value);return
        group,subtype=value.get('category','存档、崩溃与其他 / 其他问题或新功能建议').split(' / ',1)
        if group not in CATEGORIES or subtype not in CATEGORIES[group]:raise ValueError('无效反馈分类')
        self.kind.set(value.get('kind','问题反馈'));self.group.set(group);self.select_group();self.subtype.set(subtype)
        from feedback_form_ui import change_kind
        change_kind(self,self.kind.get())
        self.title.set(value.get('title',''));self.second_page()
        self.description.delete('1.0','end');self.description.insert('1.0',value.get('description',''))
        extra=dict(value.get('context_extra',{}));factory=self.context_factory
        self.context_factory=lambda:dict(factory(),**extra)

    def rating_page(self,value):
        from feedback_form_ui import rating
        rating(self,value)

    def _poll_ui(self):
        if self.closed:return
        for unused in range(8):
            try:callback=self._pending.get_nowait()
            except queue.Empty:break
            callback()
        if not self.closed:self._poll_job=self.top.after(75,self._poll_ui)

    def label(self,parent,text,color='#E8E5DA',**kw):
        from feedback_form_ui import label
        return label(self,parent,text,color,**kw)

    def button(self,parent,text,command,**kw):
        from feedback_form_ui import button
        return button(self,parent,text,command,**kw)

    def mark_issue(self):
        try:
            diary=self.context_factory().get('_runtime_diagnostics')
            if diary:
                result=diary.mark()
                self.status.set('现场已记录' if result['available'] else '已记录 · 暂无有效游戏数据')
            else:self.status.set('暂无运行记录')
        except Exception:self.status.set('现场记录暂不可用')

    def first_page(self):
        from feedback_form_ui import problem
        problem(self)

    def select_group(self):
        from feedback_form_ui import select_group
        select_group(self)

    def second_page(self):
        self.page2=self.page1;self.description.focus_set()

    def back(self):
        self.group_choices.focus_set()

    def add_screenshots(self):
        from tkinter import filedialog,messagebox
        chosen=filedialog.askopenfilenames(parent=self.top,title='选择截图',filetypes=[('图片','*.png *.jpg *.jpeg *.webp *.bmp')])
        if len(set(self.screenshots+list(chosen)))>4:
            messagebox.showinfo('截图数量','最多添加 4 张截图。',parent=self.top);return
        self.screenshots=list(dict.fromkeys(self.screenshots+list(chosen)));self.show_screenshots()

    def clear_screenshots(self):
        self.screenshots=[];self.show_screenshots()

    def show_screenshots(self):
        from feedback_form_ui import screenshots
        screenshots(self)

    def _post(self,callback):
        if self.closed:return
        self._pending.put(callback)

    def prepare(self,action):
        from tkinter import messagebox
        if self.busy:return
        form={'kind':self.kind.get(),'category':self.group.get()+' / '+self.subtype.get(),
              'title':self.title.get().strip(),'description':self.description.get('1.0','end-1c').strip(),
              'screenshots':tuple(self.screenshots),'include_device':self.with_device.get(),'include_logs':self.with_logs.get(),'include_fingerprint':self.with_fingerprint.get(),
              'include_claim':self.with_claim.get()}
        if self.rating_mode:
            from exit_survey import rating_prefill
            try:rating=rating_prefill(self._rating_stars,form['description'])
            except ValueError as error:self.status.set(str(error));return
            form.update({key:rating[key] for key in ('kind','category','title','description')})
        if not form['title'] or not form['description']:
            messagebox.showinfo('填写反馈','请先填写标题和描述。',parent=self.top);return
        key=repr(form)
        if action in ('online','github'):
            token,message=self.guard.begin('feedback',key)
            if not token:self.status.set(message);return
            self.request_token,self.request_key=token,key
        try:
            context=self.context_factory()  # Read GUI variables only on the Tk thread.
            if self.rating_mode:context=dict(context,**rating['context_extra'])
            else:context=dict(context,incident=dict(time_hint=self.incident_time.get().strip()[:120],frequency=self.frequency.get(),source='user_input'))
            cache_key=(key,context_cache_key(context))
            use_cached=self.prepared_key==cache_key and time.monotonic()-getattr(self,'prepared_at',0)<60
        except Exception as error:
            self._release_request()
            self.status.set('暂时无法读取运行信息：'+redact(str(error),self.private_paths));return
        self.busy=True;self.status.set('正在整理反馈包…')
        for button in self.actions:button.configure(state='disabled')
        def work():
            try:
                report=self.prepared if use_cached else self.store.prepare(**form,context=context,log_files=self.log_files,private_paths=self.private_paths)
                online=check_github() if action=='github' else (check_anonymous() if action=='online' else None)
                self._post(lambda:self.finished(report,cache_key,action,online))
            except Exception as error:
                self._post(lambda message=redact(str(error),self.private_paths):self.failed(message))
        try:threading.Thread(target=work,name='FeedbackPrepare',daemon=True).start()
        except Exception as error:self.failed(redact(str(error),self.private_paths))

    def _release_request(self,accepted=False):
        token=self.request_token
        if not token:return
        self.request_token=None
        self.guard.finish('feedback',token,self.request_key,accepted=accepted)

    def failed(self,message):
        self._release_request()
        self.busy=False
        for button in self.actions:button.configure(state='normal')
        self.status.set('反馈包未完成：'+message)

    def finished(self,report,key,action,online):
        try:self._finished(report,key,action,online)
        except Exception as error:self.failed(redact(str(error),self.private_paths))
        finally:self._release_request()

    def _finished(self,report,key,action,online):
        from tkinter import filedialog
        self.prepared,self.prepared_key,self.busy=report,key,False
        self.prepared_at=time.monotonic()
        for button in self.actions:button.configure(state='normal')
        logging.getLogger('KingdomTrainer').info('[FEEDBACK_PREPARED] report=%s category=%s screenshots=%d logs=%s',report['report_id'],report['category'],len(self.screenshots),self.with_logs.get())
        self.status.set('反馈包已生成 · 未上传')
        from feedback_form_ui import receipt
        receipt(self,report)
        if action=='preview':
            from feedback_form_ui import preview
            preview(self,report)
        elif action=='export':
            target=filedialog.asksaveasfilename(parent=self.top,title='保存离线反馈包',defaultextension='.zip',initialfile=report['package'],filetypes=[('反馈压缩包','*.zip')])
            if target:
                try:
                    if Path(target).resolve()!=Path(report['zip_path']).resolve():shutil.copyfile(report['zip_path'],target)
                    self.status.set('离线反馈包已保存')
                except OSError:self.status.set('保存失败 · 本机反馈包已保留')
        elif action=='online':
            if Path(report['zip_path']).stat().st_size>ANONYMOUS_PACKAGE_LIMIT:
                os.startfile(report['folder'])
                self.status.set('超过上传上限 · 请减少截图，或保存离线包')
                return
            self.copy(report['body'])
            opened=webbrowser.open(anonymous_url(report))
            self._release_request(accepted=bool(opened))
            if opened:self.store.record(report,'anonymous_browser_opened')
            os.startfile(report['folder'])
            self.status.set('提交页已打开 · 上传 ZIP 并提交' if opened else '提交页未打开 · 反馈包已保留')
        elif action=='github':
            self.copy(report['body'])
            opened=webbrowser.open(issue_url(report))
            self._release_request(accepted=bool(opened))
            if opened:self.store.record(report,'browser_opened')
            os.startfile(report['folder'])
            self.status.set('GitHub 已打开 · 正文已复制，附上 ZIP 后提交' if opened else 'GitHub 未打开 · 反馈包已保留')

    def copy(self,text,*,claim=False):
        # Only an explicit claim-code control may copy the locally held secret.
        if claim and CLAIM_CODES_PAUSED:
            return
        if not (claim and re.fullmatch(r'KTF-(?:[A-F0-9]{4}-){8}[A-F0-9]{4}',str(text))):
            text=redact(text,self.private_paths)
        self.top.clipboard_clear();self.top.clipboard_append(text)


def add_feedback_card(parent,owner,version,session_id,session_file,log_file,build_id=None):
    import tkinter as tk
    from tkinter import messagebox,simpledialog,ttk
    try:
        store=getattr(owner,'feedback_store',None) or FeedbackStore()
        owner.feedback_store=store
    except OSError:
        tk.Label(parent,text='反馈目录暂不可写，请检查当前用户目录的权限。',bg='#12131A',fg='#FF8A80').pack(fill='x');return
    from feedback_form_ui import BG,SURFACE,FIELD,INK,MUTED,GOLD
    from crownwatch_ui.modal_shell import Panel
    from crownwatch_ui.layout import TEAL
    workspace=Panel(parent,'问题反馈与功能建议',TEAL,'signal');workspace.pack(fill='x',pady=(0,12))
    card=workspace.content
    id_var=tk.StringVar(value='匿名设备编号：'+store.device_id)
    tk.Label(card,textvariable=id_var,font=('Microsoft YaHei UI',8),bg=SURFACE,fg=MUTED).pack(anchor='w',padx=14,pady=(0,10))
    def context():
        from camera_projection import projection_evidence
        from diagnostic_environment import collect_environment,ui_environment
        from diagnostic_capture import collect_game_evidence
        from diagnostic_support import collect_support_evidence
        game_version,version_source=cached_game_version(owner)
        prepare_compatibility = getattr(owner, 'prepare_compatibility_probe', None)
        return {'trainer_version':version,'build':build_id or '未提供','session_id':session_id,
            'os':platform.platform(),'os_version':system_description(),'architecture':platform.machine(),
            'game_version':game_version,'game_version_source':version_source,
            'connected':bool(getattr(owner.hooker,'h_process',None)),
            'execution_diagnostics':list(getattr(owner.hooker,'_execution_diagnostics',())), 'feature_execution':dict(getattr(owner.hooker,'_feature_execution',{})),'scene_generation':getattr(owner.hooker,'_scene_generation',0),
            'engine':cached_engine_report(owner),
            'core_status':owner.hooker.get_core_status(),
            'core_capabilities':dict(getattr(owner.hooker,'_core_capabilities',{})),
            'hud_projection':projection_evidence(owner.hooker),
            'features':dict(owner.cheat_states),'window':getattr(owner,'_hud_window_state',None),
            'hud_options':getattr(owner,'_hud_options',{}),'map_style':owner.minimap_mode.get(),
            'radial_wheel':dict(getattr(owner,'_radial_config',{})),
            'hud_scan_ms':round(getattr(owner.hooker,'_hud_scan_ms',0),2),
            'campaign_tools':getattr(owner,'campaign_diagnostic_report',lambda:{})(),
            'monarch_speed':owner.monarch_speed.get(),'npc_speed':owner.npc_speed.get(),
            '_runtime_diagnostics':getattr(owner.hooker,'_runtime_diagnostics',None),
            'ui_environment':ui_environment(owner.root,getattr(owner,'_hud_window_state',None)),
            'hud_layout':__import__('hud_layout').overlay_diagnostics(getattr(owner,'overlay',None)),
            '_diagnostic_environment':collect_environment,
            '_compatibility_probe':prepare_compatibility() if prepare_compatibility else None,
            '_game_capture':lambda:collect_game_evidence(owner.hooker),
            '_support_capture':lambda:collect_support_evidence(owner.hooker,build_id,version,game_folder=owner.game_folder),
            '_game_log_files':lambda:known_game_logs(owner.game_folder),
            '_game_fingerprint':owner.hooker.fingerprint_collector.last_report or getattr(owner.hooker,'fingerprint_report',None)}
    def launch(prefill=None):
        from crownwatch_ui.window_registry import preparing, show_page
        previous=getattr(owner,'_feedback_page',None)
        if previous is not None and previous.top.winfo_exists():
            if prefill and getattr(previous.top,'_cw_warmed',False) and not preparing(previous.top):
                previous.prefill(prefill)
            show_page(previous.top)
            return previous
        files=lambda:feedback_log_files(session_file,log_file)
        window=FeedbackWindow(owner.root,store,context,files,
                       (owner.game_folder,os.environ.get('USERPROFILE'),str(store.directory)),prefill=prefill)
        owner._feedback_page=window
        return window
    owner.open_feedback=launch
    def reset():
        if messagebox.askyesno('重置匿名编号','新反馈将使用新编号，已生成的反馈仍保留旧编号。\n确定重置吗？',parent=owner.root):
            id_var.set('匿名设备编号：'+store.reset_identity())
    def copy_id():
        owner.root.clipboard_clear();owner.root.clipboard_append(redact(store.device_id))
    def history():
        from feedback_form_ui import history
        return history(owner.root,store)
    owner.open_feedback_history=history
    actions=tk.Frame(card,bg=SURFACE);actions.pack(fill='x',padx=14,pady=(0,10))
    for text,command in (('提交问题 / 建议',launch),('我的反馈',history),('复制编号',copy_id),('重置编号',reset)):
        desktop_button(actions,text=text,command=command,bg=FIELD,fg=GOLD if command is launch else INK,activebackground='#35434A',activeforeground=INK,relief='flat',padx=10,pady=6,font=('Microsoft YaHei UI',9)).pack(side='left',padx=(0,8))
