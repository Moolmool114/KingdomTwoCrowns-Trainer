def delta_view(previous,current):
    """Use only an acknowledged base of the same page and scene."""
    if previous is None or current.keys()!=previous.keys():return None
    for key in ('active','ready','language','scope','realm','locked'):
        if previous.get(key)!=current.get(key):return None
    before=previous.get('sections',())
    after=current.get('sections',())
    if [item['id'] for item in before]!=[item['id'] for item in after]:return None
    fields={key:value for key,value in current.items() if key!='sections' and previous[key]!=value}
    changed={row['id']:row for old,row in zip(before,after) if row!=old}
    return dict(fields=fields,sections=changed)
