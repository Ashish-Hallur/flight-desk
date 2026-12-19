"""Constrain Qwen's choices, then independently validate the proposed briefing."""
import json
from urllib.request import Request, urlopen

from assessment import REPORTED, CLEAR, UNKNOWN

ACTIONS = {
    'airline':'Check your flight with the airline before leaving.',
    'buffer':'Allow extra time for possible disruption.',
    'arrival':'Monitor conditions at the arrival airport.',
    'recheck':'Recheck the route closer to departure.',
    'normal':'Keep your plans and recheck before departure.',
    'dates':'Choose a future travel window.'
}


def choices(result):
    status = result['status']
    if all(a['passed'] for a in result['trip']):
        return ['dates'], ['Both selected times have passed.']
    if status==REPORTED:
        reasons = ['An airport program overlaps this trip.']
        for f in result['findings'][:6]:
            if f['level']=='reported':
                reasons.append(f"The FAA reports a {f['condition'].lower()} at {f['airport']}.")
        return ['airline','buffer'], list(dict.fromkeys(reasons))
    if status==UNKNOWN:
        return ['recheck','airline'], ['Weather coverage is incomplete.',
                                      'The feeds leave part of the trip unassessed.']
    if status==CLEAR:
        return ['normal','recheck'], ['No screening threshold was met in the available data.',
                                      'The covered periods show no material warning signs.']
    actions = ['recheck','airline','buffer']
    if any(f['role']=='Arrival' for f in result['findings'][:6]):
        actions.append('arrival')
    leads = []
    for f in result['findings'][:6]:
        if f['operations']:
            leads.append(f"The scope of the {f['airport']} notice needs checking.")
        else:
            suffix = ' is conditional.' if f['conditional'] else ' warrants attention.'
            leads.append(f"The {f['role'].lower()} forecast for {f['condition'].lower()} at {f['airport']}"+suffix)
    if any(f['conditional'] for f in result['findings'][:6]):
        leads.append('Some forecast conditions are conditional.')
    if any(not f['operations'] for f in result['findings'][:6]):
        leads.append('The forecast flags conditions worth watching.')
    return actions,list(dict.fromkeys(leads))


def endings(result):
    options = ['Airport conditions can change.', 'Only the airline can confirm your flight status.']
    if result['gaps']:
        options.insert(0,'Some coverage is missing.')
    if result['status']==REPORTED:
        options.insert(0,'The impact on your flight is uncertain.')
    if all(a['passed'] for a in result['trip']):
        return ['A new date allows a forward-looking check.']
    return options


def candidates(result):
    """One representative citation per ranked finding. The UI retains every citation."""
    return {f['id']:f['ids'][0] for f in result['findings'][:6]}


def task(result, retry=False):
    actions,leads = choices(result)
    ends = endings(result)
    pool = candidates(result)
    fs = result['findings'][:6]
    n = min(3,len(pool))
    # GBNF expressions pair a finding with its source ID. Select each at most once.
    def literal(s):
        return json.dumps(s,ensure_ascii=False)
    def options(strings):
        return '('+' | '.join(map(literal,strings))+')'
    def rank(rest,depth):
        if not depth:
            return literal('')
        parts = []
        for fid in rest:
            if depth==n and result['status']==REPORTED and next(f for f in fs if f['id']==fid)['level']!='reported':
                continue
            pair = json.dumps([fid,pool[fid]],separators=(',',':'))
            parts.append(literal(pair) if depth==1 else literal(pair+',')+' '+rank([i for i in rest if i!=fid],depth-1))
        return '('+' | '.join(parts)+')'
    grammar = 'root ::= '+' '.join([literal('{"ranked":['),rank(list(pool),n) if n else '',
        literal('],"action":"'),options(actions),literal('","why":"'),options(leads),literal(' '),
        options(ends),literal('"}')])
    details = [f"{f['id']} {pool[f['id']]} {f['airport']} {f['role']} {f['level']} "
               f"{'conditional ' if f['conditional'] else ''}{f['condition']}" for f in fs]
    windows = [a['code']+' '+a['window']+' '+a['label'] for a in result['trip']]
    prompt = ('You are a travel operations analyst. Rank the most actionable risks first. Prioritize reported '
              'programs over uncertain forecasts. Select a proportionate action and explain it in two short sentences. '
              'Return JSON with ranked pairs of finding and evidence IDs, action and why.\n'
              +result['status']+'\n'+' > '.join(windows)+'\n'+'\n'.join(details)
              +'\nGaps: '+(', '.join(g.split(' ·')[0] for g in result['gaps']) or 'none')
              +'\nActions: '+', '.join(actions))
    if retry:
        prompt = 'Give a grounded JSON travel briefing. '+result['status']+' '+str(details)+' '+str(actions)
    return dict(prompt=prompt,grammar=grammar)


def validate(proposal,result):
    actions,leads = choices(result)
    ids = candidates(result)
    if not isinstance(proposal,dict) or set(proposal)!={'ranked','action','why'}:
        raise ValueError('Schema')
    ranked,action,why = (proposal[k] for k in ('ranked','action','why'))
    if (not isinstance(ranked,list) or len(ranked)!=min(3,len(ids))
            or any(not isinstance(p,list) or len(p)!=2 or not isinstance(p[0],str)
                   or p[0] not in ids or ids[p[0]]!=p[1] for p in ranked)
            or len({p[0] for p in ranked})!=len(ranked)):
        raise ValueError('Unmatched citation')
    selected = [next(f for f in result['findings'] if f['id']==p[0]) for p in ranked]
    if result['status']==REPORTED and selected[0]['level']!='reported':
        raise ValueError('Priority')
    if action not in actions or (action=='arrival' and not any(f['role']=='Arrival' for f in selected)):
        raise ValueError('Action')
    if (not isinstance(why,str) or len(why)>180 or any(c.isdigit() for c in why)
            or why not in [l+' '+e for l in leads for e in endings(result)]):
        raise ValueError('Unsupported explanation')
    return dict(proposal,ai=True,guidance=ACTIONS[action])


def fallback(result):
    actions,leads = choices(result)
    return dict(ai=False,ranked=[list(pair) for pair in list(candidates(result).items())[:3]],
                action=actions[0],guidance=ACTIONS[actions[0]],why=leads[0]+' '+endings(result)[0])


def native(result,base):
    for retry in (False,True):
        spec = task(result,retry)
        payload = dict(messages=[dict(role='user',content=spec['prompt'])],grammar=spec['grammar'],
                       temperature=0,max_tokens=150,stream=False)
        try:
            req = Request(base+'/v1/chat/completions',json.dumps(payload).encode(),
                          {'Content-Type':'application/json'})
            with urlopen(req,timeout=22) as response:
                raw = json.load(response)['choices'][0]['message']['content']
            return validate(json.loads(raw),result)
        except (ValueError,KeyError,IndexError,TypeError):
            continue
        except OSError:
            break
    return fallback(result)
