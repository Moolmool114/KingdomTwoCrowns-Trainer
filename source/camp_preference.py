"""One independent, atomic preference; never stores save identities or pointers."""
import json
import os
from pathlib import Path
import tempfile

def persistent_preference_path():
    """The camp whitelist remains independent of install/profile resets."""
    return Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'AppData'/'Local')))/'KingdomTrainer'/'camp_preference.json'


class CampPreference:
    def __init__(self,path):
        self.path=Path(path);self.enabled=False;self.known=False;self.error=None
        try:
            value=json.loads(self.path.read_text(encoding='utf-8'))
            if value.get('schema')!=1 or type(value.get('enabled')) is not bool:
                raise ValueError('营地开关设置格式不正确')
            self.enabled=value['enabled'];self.known=True
        except FileNotFoundError:pass
        except (OSError,ValueError,TypeError,AttributeError) as error:self.error=str(error)

    def set_enabled(self,enabled):
        enabled=bool(enabled)
        if self.known and self.enabled==enabled:return
        self.path.parent.mkdir(parents=True,exist_ok=True)
        temporary=None
        try:
            with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=self.path.parent,
                                              prefix='camp_',suffix='.tmp',delete=False) as stream:
                temporary=Path(stream.name)
                json.dump({'schema':1,'enabled':enabled},stream,ensure_ascii=False)
                stream.flush();os.fsync(stream.fileno())
            temporary.replace(self.path)
        finally:
            if temporary and temporary.exists():temporary.unlink()
        self.enabled=enabled;self.known=True;self.error=None
