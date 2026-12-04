"""On-demand, local island search. No timers, engine reads, network or large IME.

Names remain authoritative; aliases/phonetics only affect result ranking.
The caller supplies the already-disclosed map roster, including its identities.
"""
import re
import unicodedata
from functools import lru_cache
from itertools import product

from map_search_data import PHONETICS
from ui_language import tr

ALIASES = {
    '王城': ('大本营','城堡','城镇','主城','基地','keep','castle'),
    '流民营': ('难民营','乞丐营地','难民','流民','camp','beggars'),
    '居民屋': ('居民室','居民营','居民房','升级营地','居民屋下的流民','citizen house'),
    '农庄': ('农场','农舍','田地','farmland','farm'),
    '马厩': ('坐骑仓库','马棚','stable'),
    '工匠工具铺': ('锤子铺','锤子','工具店','锤铺','hammer shop'),
    '弓箭铺': ('弓店','弓铺','弓箭店','bow shop'),
    '镰刀铺': ('农具铺','农具','农夫铺','scythe shop'),
    '面包房／酿造塔': ('面包店','面包房','啤酒店','蛋糕','bakery','bread'),
    '隐士屋': ('隐士房','隐士小屋','影视屋','hermit'),
    '城墙': ('围墙','防线','wall'),
    '箭塔': ('弓箭塔','塔楼','tower'),
    '传送门': ('怪物门','刷怪门','魔门','portal'),
    '悬崖洞穴': ('魔窟','洞穴','山洞','悬崖魔窟','cave'),
    '宝石箱': ('钻石箱','钻石','宝石','gems'),
    '伙伴招募点': ('狗狗','狗点','狗窝','猎犬','dog'),
    '旅行商人': ('商人','商队','merchant'),
    '神像': ('雕像','祭坛','statue'),
}


@lru_cache(maxsize=4096)
def normalize(text):
    text=unicodedata.normalize('NFKC',str(text or '')).casefold()[:96]
    text=''.join(c for c in unicodedata.normalize('NFD',text) if not unicodedata.combining(c))
    return ''.join(c for c in text if c.isalnum())


@lru_cache(maxsize=512)
def _phonetic_base(value):
    choices=[PHONETICS.get(c,(c.casefold(),)) for c in unicodedata.normalize('NFKC',value)]
    result=[]
    for count,syllables in enumerate(product(*choices)):
        result.extend((normalize(''.join(syllables)),normalize(''.join(s[:1] for s in syllables))))
        if count>=11:break
    return tuple(dict.fromkeys(p for p in result if p))


@lru_cache(maxsize=512)
def terms(name, translated=None):
    # Frozen finite catalogue syllables; unknown future names still match as text.
    clean=re.sub(r'\s*[·•]\s*(?:Lv\.?|等级).*','',str(name),flags=re.I)
    originals=[clean,translated or tr(clean)]
    for canonical,aliases in ALIASES.items():
        if canonical in clean:originals.extend(aliases)
    originals=tuple(dict.fromkeys(originals))
    direct=tuple(dict.fromkeys(value for s in originals if (value:=normalize(s))))
    phonetic=[]
    for value in originals:
        # Scene-generated identifiers often differ only in a trailing number.
        # Share their syllable conversion without dropping the number from the
        # actual search term or collapsing distinct target identities.
        match=re.fullmatch(r'(.*?)(\d*)',str(value)[:96]);base,digits=match.groups()
        phonetic.extend(p+digits for p in _phonetic_base(base))
    return direct,tuple(dict.fromkeys(p for p in phonetic if p))


def fuzzy_spelling(value):
    # Standard user-selectable fuzzy IME confusions, used only as a lower tier.
    return value.replace('zh','z').replace('ch','c').replace('sh','s').replace('ng','n')


def edit_distance(a,b,limit):
    """Threshold-bounded Levenshtein; short abbreviations never fuzzy-match."""
    if abs(len(a)-len(b))>limit:return limit+1
    previous=list(range(len(b)+1))
    for i,letter in enumerate(a,1):
        row=[i]+[limit+1]*len(b)
        for j in range(max(1,i-limit),min(len(b),i+limit)+1):
            row[j]=min(row[j-1]+1,previous[j]+1,previous[j-1]+(letter!=b[j-1]))
        if min(row)>limit:return limit+1
        previous=row
    return previous[-1]


@lru_cache(maxsize=1024)
def _score_terms(query,name,translated):
    if not query:return 0
    canonical=normalize(name)
    if query==canonical or query==normalize(translated):return 0
    if canonical.startswith(query):return 1
    if query in canonical:return 2
    direct,phonetic=terms(name,translated)
    if query in direct:return 3
    if any(p.startswith(query) for p in direct):return 4
    if any(query in p for p in direct):return 5
    if query in phonetic:return 6
    if any('\u3400'<=c<='\u9fff' for c in query) and len(query)>=2:
        # Common homophone input mistakes (e.g. 农装/引士) use the same bounded
        # catalogue syllables; exact written names still always rank first.
        _,query_phonetic=terms(query,query)
        if any(q in phonetic for q in query_phonetic if len(q)>=3):return 9
    if len(query)>=2 and any(p.startswith(query) for p in phonetic):return 7
    if len(query)>=3 and any(query in p for p in phonetic):return 8
    folded=fuzzy_spelling(query)
    if len(query)>=4 and any(folded==fuzzy_spelling(p) for p in phonetic):return 10
    if len(query)>=4:
        limit=1 if len(query)<8 else 2
        # A Latin spelling cannot be within one/two edits of several unknown
        # Han characters. Avoid a full edit matrix for future untransliterated
        # names; known catalogue pinyin remains plain ASCII and is unaffected.
        candidates=(p for p in direct+phonetic if len(p)>=4 and
                    (not query.isascii() or p.isascii()))
        best=min((edit_distance(query,p,limit) for p in candidates),default=limit+1)
        if best<=limit:return 12+best
    return None


@lru_cache(maxsize=1024)
def score(query,name,translated):
    canonical=normalize(name);english=normalize(translated)
    if not query:return 0
    if query in (canonical,english):return 0
    if canonical.startswith(query):return 1
    if query in canonical:return 2
    # Keep full identities/text/digit queries, while sharing language work for
    # generated names that differ only in their instance suffix. This avoids
    # thrashing the bounded caches on a map with thousands of future names.
    if not any(c.isdigit() for c in query):
        name=name.rstrip('0123456789');translated=translated.rstrip('0123456789')
    return _score_terms(query,name,translated)


def rank_locations(rows,query):
    query=normalize(query)[:64]
    ranked=[];by_name={};digits=re.findall(r'\d+',query);numbered=bool(digits)
    for row in rows:
        name=row['name']
        if numbered and any(value not in normalize(name) for value in digits):continue
        key=name if numbered else name.rstrip('0123456789')
        if key not in by_name:by_name[key]=score(query,key,tr(key))
        value=by_name[key]
        if key!=name:
            canonical=normalize(name)
            if query==canonical:value=0
            elif canonical.startswith(query):value=1
            elif query in canonical:value=2
            elif value==0:value=4
        if value is not None:
            distance=row.get('distance')
            ranked.append((value,abs(distance) if distance is not None else float('inf'),row['x'],row['target'][0],row))
    ranked.sort(key=lambda item:item[:4])
    return tuple(item[-1] for item in ranked)
