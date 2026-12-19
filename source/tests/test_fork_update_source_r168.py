"""R168: this fork checks its own update branch and Releases, not the upstream feed."""
from importlib.machinery import SourceFileLoader
import json
from pathlib import Path

import pytest

import cloud_updates as cloud
from release_version import remote_version, version_key


ROOT = Path(__file__).resolve().parents[1]
BRANCH = 'adapt/new-game-version'
RAW = f'https://raw.githubusercontent.com/ofeng486/KingdomTwoCrowns-Trainer/{BRANCH}/version.json'
CDN = f'https://cdn.jsdelivr.net/gh/ofeng486/KingdomTwoCrowns-Trainer@{BRANCH}/version.json'
DOWNLOAD = f'https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases/download/v4.0.1-R166/Crownwatch_local.zip'


@pytest.fixture(scope='module')
def main():
    return SourceFileLoader('fork_update_source_r168_main', str(ROOT / 'KingdomTrainer.pyw')).load_module()


def test_fork_update_mirrors_and_release_assets_are_allowed():
    for url in (RAW, 'https://ghfast.top/' + RAW, CDN,
                CDN.replace('cdn.jsdelivr.net', 'gcore.jsdelivr.net'),
                CDN.replace('cdn.jsdelivr.net', 'testingcf.jsdelivr.net')):
        assert cloud.safe_update_url(url), url
    for url in (DOWNLOAD, 'https://ghfast.top/' + DOWNLOAD,
                'https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases',
                'https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases/latest',
                'https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases/tag/v4.0.1-R166'):
        assert cloud.safe_download_url(url), url


def test_fork_allowlist_stays_narrow():
    assert not cloud.safe_update_url(RAW.replace(BRANCH, 'main'))
    assert not cloud.safe_update_url(RAW.replace(BRANCH, 'other-branch'))
    assert not cloud.safe_update_url(RAW.replace('ofeng486', 'attacker'))
    assert not cloud.safe_download_url(DOWNLOAD.replace('ofeng486', 'attacker'))
    assert not cloud.safe_download_url(DOWNLOAD.replace('releases/download/', 'issues/download/'))


def test_runtime_feed_and_override_config_use_fork_branch(main):
    assert main.CLOUD_UPDATE_URLS == [RAW, 'https://ghfast.top/' + RAW, CDN,
                                      CDN.replace('cdn.jsdelivr.net', 'gcore.jsdelivr.net'),
                                      CDN.replace('cdn.jsdelivr.net', 'testingcf.jsdelivr.net')]
    assert all('Moolmool114' not in url for url in main.CLOUD_UPDATE_URLS)
    config = json.loads((ROOT / 'update_config.json').read_text(encoding='utf-8'))
    assert config['update_urls'] == main.CLOUD_UPDATE_URLS
    assert all(cloud.safe_update_url(url) for url in config['update_urls'])
    assert main.UPDATE_GITHUB_URL == 'https://github.com/ofeng486/KingdomTwoCrowns-Trainer'
    assert main.UPDATE_RELEASES_URL == main.UPDATE_GITHUB_URL + '/releases'


def test_unsigned_fork_feed_can_raise_update_version_and_points_at_fork_asset():
    feed = {'version': '4.0.1 R166', 'revision': 166, 'game_version': '2.5.4',
            'download_url': DOWNLOAD, 'changelog': '本地适配更新', 'alert_enabled': False}
    data = cloud._parse(json.dumps(feed).encode('utf-8'), verify=None)
    assert data['_signature_verified'] is False
    assert remote_version(data) == '4.0.1 R166'
    assert version_key(remote_version(data)) > version_key('4.0.0 R165')
    assert cloud.safe_download_url(data['download_url'])


def test_published_feed_stays_r166_while_local_source_builds_r180(main):
    feed = json.loads((ROOT.parent / 'version.json').read_text(encoding='utf-8'))
    assert 'signature' not in feed
    # R166 is still the last published package. R180 is a local self-test
    # build: do not point the public feed at an asset that was not uploaded.
    assert main.APP_VERSION == '4.0.2'
    assert main.BUILD_ID.endswith('-r180')
    assert main.APP_DISPLAY_VERSION == '4.0.2 R180'
    assert remote_version(feed) == '4.0.1 R166'
    assert version_key(main.APP_DISPLAY_VERSION) > version_key(remote_version(feed))
    assert feed['revision'] == 166 and feed['game_version'] == '2.5.4'
    tag = 'v4.0.1-R166-ofeng486'
    asset = 'Crownwatch_v4.0.1_R166_Game2.5.4_20261217.zip'
    base = 'https://github.com/ofeng486/KingdomTwoCrowns-Trainer/releases'
    assert feed['tag_name'] == tag
    assert feed['release_url'] == f'{base}/tag/{tag}'
    assert feed['download_url'] == f'{base}/download/{tag}/{asset}'
    assert feed['size'] == 67530460
    assert feed['sha256'] == 'e74315c201c79cd158d19b543edfbe723d2660d8ac55ecedd11c372e773cdd6e'
    assert feed['alert_enabled'] is False
    assert cloud.safe_download_url(feed['download_url'])
    assert cloud.safe_download_url(feed['release_url'])
    assert 'ofeng486' in feed['download_url']
