"""Refresh the offline HTML from the two sources used by native help."""
from html import escape
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / 'docs'


def render_manual(sections):
    output = []
    for section in sections:
        output.append(f'<section id="{escape(section.key)}"><h2>{escape(section.title)}</h2>')
        if section.introduction:
            output.append(f'<p class="note">{escape(section.introduction)}</p>')
        output.append('<table><thead><tr><th>按钮或地点</th><th>怎么用</th></tr></thead><tbody>')
        for name, description in section.entries:
            output.append(f'<tr><td>{escape(name)}</td><td>{escape(description)}</td></tr>')
        output.append('</tbody></table></section>')
    return '\n'.join(output)


def render_figure(name, figure):
    width, height = figure['size']
    caption = escape(figure['caption'][0])
    output = [f'<figure class="help-figure" style="max-width:{width}px">',
              '<div class="help-shot">',
              f'<img src="compatibility/{escape(name)}.png" width="{width}" height="{height}" loading="lazy" alt="{caption}">']
    for number, (left, top, right, bottom) in enumerate(figure['marks'], 1):
        position = f'left:{100*left/width:.3f}%;top:{100*top/height:.3f}%;'
        size = f'width:{100*(right-left)/width:.3f}%;height:{100*(bottom-top)/height:.3f}%'
        badge = (f'left:clamp(12px,{100*left/width:.3f}%,calc(100% - 12px));'
                 f'top:clamp(12px,calc({100*top/height:.3f}% - 5px),calc(100% - 12px))')
        output.append(f'<span class="help-mark" style="{position}{size}" aria-hidden="true"></span>')
        output.append(f'<b class="help-badge" style="{badge}" aria-hidden="true">{number}</b>')
    output.append(f'</div><figcaption>{caption}</figcaption></figure>')
    return '\n'.join(output)


def render_topics(key, title, intro, topics, figures, result_heading):
    from crownwatch_ui.help_content import step_figures

    output = [f'<section id="{key}" class="compat">', f'<h2>{title}</h2>',
              f'<p class="note">{intro}</p>', '<div class="compat-index">']
    for topic in topics:
        output.append(f'<a href="#{escape(topic["id"])}">{escape(topic["title"][0])}</a>')
    output.append('</div>')
    for topic in topics:
        output.append(f'<div id="{escape(topic["id"])}" class="compat-item">')
        output.append(f'<h3>{escape(topic["title"][0])}</h3><p>{escape(topic["intro"][0])}</p>')
        if topic.get('warning'):
            output.append(f'<p><strong>{escape(topic["warning"][0])}</strong></p>')
        images = step_figures(topic)
        if 0 in images:
            output.append(render_figure(images[0], figures[images[0]]))
        result = f'<p><strong>{result_heading}</strong>　{escape(topic["verify"][0])}</p>'
        early_result = key != 'compat' and 0 in images
        if early_result:
            output.append(result)
        output.append('<ol>')
        for number, (heading, body) in enumerate(topic['steps'], 1):
            output.append(f'<li><strong>{escape(heading[0])}</strong><p>{escape(body[0])}</p>')
            if number in images:
                output.append(render_figure(images[number], figures[images[number]]))
            output.append('</li>')
        output.append('</ol>')
        if not early_result:
            output.append(result)
        if effect := topic.get('effect'):
            output.append('<h4>游戏里的样子</h4>')
            output.append(render_figure(effect, figures[effect]))
        if 'followup' in topic:
            output.append(f'<p><strong>还不行的话，记下这些</strong>　{escape(topic["followup"][0])}</p>')
        for title, _translation, url in topic.get('refs', ()):
            output.append(f'<p><a href="{escape(url)}">{escape(title)}</a></p>')
        output.append('</div>')
    output.append('</section>')
    return '\n'.join(output)


def render_quickstart(content):
    return render_topics('quickstart', '新手图解', '选一件想做的事，对照截图里的圈号操作。',
                         content['quickstart'], content['figures'], '点完会看到')


def render_walkthroughs(content):
    return render_topics('walkthroughs', '常用功能图解', '按顺序操作。截图上的圈号可以帮你找到按钮，也有游戏画面里的效果示例。',
                         content['walkthroughs'], content['figures'], '点完会看到')


def render_chapter(content):
    return render_topics('compat', '图文排查指引',
                         '找一个和你遇到的情况最像的标题。能打开软件时，也可以在「故障排查」选中一行，再点「查看图文指引」。',
                         content['topics'], content['figures'], '看到这些就好了')


def main():
    sys.path.insert(0, str(ROOT))
    from crownwatch_ui.help_content import guide_content, manual_content

    manual = DOCS / '使用说明书.html'
    sections = manual_content()
    content = guide_content()
    value = manual.read_text(encoding='utf-8')
    start = value.find('<section id="quickstart" class="compat">')
    if start < 0:
        start = value.index('<section id="s0">')
    compatibility = value.index('<section id="compat" class="compat">', start)
    end = value.index('</section>', compatibility) + len('</section>')
    body = '\n'.join((render_quickstart(content), render_walkthroughs(content),
                      render_manual(sections), render_chapter(content)))
    value = value[:start] + body + value[end:]
    nav_start = value.index('<nav aria-label="目录">')
    nav_end = value.index('</nav>', nav_start) + len('</nav>')
    links = ''.join(f'<a href="#{escape(section.key)}">{escape(section.title)}</a>' for section in sections)
    nav = ('<nav aria-label="目录"><a href="#quickstart">新手图解</a>'
           f'<a href="#walkthroughs">常用功能图解</a>{links}<a href="#compat">图文排查指引</a></nav>')
    value = value[:nav_start] + nav + value[nav_end:]
    manual.write_text(value, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()
