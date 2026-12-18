"""Build a slot-19 test copy of a program's start, to chase the backward kick at program start (2026-12-18).

Keeps the main 'when program starts' stack up to and including its first 'move' (expected:
hat -> set movement motors -> set movement speed -> move), plus any EMPTY extra 'when program starts' hats
(Leaf cutters has one). Everything else (later blocks, My Blocks, loose stacks) is removed. No number changes,
so the program ends by itself right after the first move.
--staged adds 'wait 1 seconds' after the hat, after 'set movement motors' and after 'set movement speed',
so a video or BLE log shows which block a kick follows.
Run from the project root (refuses to overwrite):
  python3 -I tools/build_kick_test.py <source.llsp3> <out.llsp3> <name> [--staged]
"""
import copy, io, json, os, sys, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_gyro_mission6_7_11 import new_id
from split_mission7_11 import stack_ids

TEST_SLOT = 19
STAGE_WAIT_S = '1'
HAT = 'flipperevents_whenProgramStarts'
PREFIX = [HAT, 'flippermove_setMovementPair', 'flippermove_movementSpeed', 'flippermove_move']


def sprite(project):
    return next(t for t in project['targets'] if not t['isStage'])


def build(src, out, name, staged):
    if os.path.exists(out):
        sys.exit(f'{out} already exists. Move it away first (never overwritten without approval).')
    outer = zipfile.ZipFile(io.BytesIO(src))
    inner = zipfile.ZipFile(io.BytesIO(outer.read('scratch.sb3')))
    project, manifest = json.loads(inner.read('project.json')), json.loads(outer.read('manifest.json'))
    t = sprite(project)
    B = t['blocks']
    hats = [k for k, v in B.items() if v.get('topLevel') and v['opcode'] == HAT]
    main = [k for k in hats if B[k]['next']]
    assert len(main) == 1, f'expected one non-empty start stack, found {len(main)}'
    chain = main
    while len(chain) < len(PREFIX):
        chain = chain + [B[chain[-1]]['next']]
    assert [B[k]['opcode'] for k in chain] == PREFIX, 'start blocks differ from the expected prefix'
    pair_menu = B[B[chain[1]]['inputs']['PAIR'][1]]
    assert any(f[0] == 'BA' for f in pair_menu['fields'].values()), 'movement pair is not BA'
    wait_template = next((copy.deepcopy(v) for v in B.values() if v['opcode'] == 'control_wait'), None)

    B[chain[-1]]['next'] = None
    keep = set().union(*(stack_ids(B, h) for h in hats))
    for k in set(B) - keep:
        del B[k]
    t['comments'] = {k: c for k, c in t.get('comments', {}).items() if c.get('blockId') is None or c['blockId'] in B}

    if staged:
        assert wait_template, 'source has no wait block to copy the format from'
        for k in chain[:-1]:
            w, after = new_id(set(B)), B[k]['next']
            B[w] = dict(wait_template, parent=k, next=after, topLevel=False, inputs={'DURATION': [1, [5, STAGE_WAIT_S]]})
            for extra in ('x', 'y', 'comment'):
                B[w].pop(extra, None)
            B[after]['parent'], B[k]['next'] = w, w

    for k, v in B.items():   # links are consistent
        if v.get('next'):
            assert B[v['next']]['parent'] == k, k
        assert v['parent'] is None or v['parent'] in B, k

    manifest['name'], manifest['slotIndex'] = name, TEST_SLOT
    ni = io.BytesIO()
    with zipfile.ZipFile(ni, 'w', zipfile.ZIP_DEFLATED) as zo:
        for i in inner.infolist():
            zo.writestr(i, json.dumps(project, separators=(',', ':')).encode() if i.filename == 'project.json' else inner.read(i))
    no = io.BytesIO()
    with zipfile.ZipFile(no, 'w', zipfile.ZIP_DEFLATED) as zo:
        for i in outer.infolist():
            zo.writestr(i, ni.getvalue() if i.filename == 'scratch.sb3'
                        else json.dumps(manifest, separators=(',', ':')).encode() if i.filename == 'manifest.json' else outer.read(i))
    with open(out + '.tmp', 'wb') as f:
        f.write(no.getvalue())
    os.replace(out + '.tmp', out)

    # reopen and show what will run
    z = zipfile.ZipFile(out)
    assert z.testzip() is None and json.loads(z.read('manifest.json'))['slotIndex'] == TEST_SLOT
    R = sprite(json.loads(zipfile.ZipFile(io.BytesIO(z.read('scratch.sb3'))).read('project.json')))['blocks']
    k, steps = main[0], []
    while k:
        steps.append(R[k]['opcode'].split('_', 1)[1])
        k = R[k]['next']
    empty = sum(1 for v in R.values() if v.get('topLevel') and v['opcode'] == HAT and not v['next'])
    print(f'wrote {out}: slot {TEST_SLOT}, name {name!r}, {len(R)} blocks, runs: {" -> ".join(steps)}; '
          f'empty start hats kept: {empty}')


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if a != '--staged']
    if len(args) != 3:
        sys.exit(__doc__)
    source, out, name = args
    data = open(source, 'rb').read()
    build(data, out, name, '--staged' in sys.argv)
    assert open(source, 'rb').read() == data, 'source changed!'
