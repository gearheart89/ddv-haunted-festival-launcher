"""Developer-only: pin this exact verified installation for distribution."""
from hashlib import file_digest
import json
from pathlib import Path
import sys

from core import EXPECTED_ASSEMBLY, EXPECTED_BUILD


def build(game):
    game = Path(game).resolve()
    if (game / 'FullVersion.txt').read_text().strip() != EXPECTED_BUILD:
        raise ValueError('Unexpected build')
    with (game / 'GameAssembly.dll').open('rb') as stream:
        if file_digest(stream, 'sha256').hexdigest() != EXPECTED_ASSEMBLY:
            raise ValueError('Unexpected game assembly')
    aa = game / 'ddv_Data/StreamingAssets/aa'
    critical = [game / p for p in ['FullVersion.txt', 'ddv.exe', 'GameAssembly.dll',
                'ddv_Data/il2cpp_data/Metadata/global-metadata.dat',
                'ddv_Data/StreamingAssets/protoDb.bin',
                'ddv_Data/StreamingAssets/itemlist/Building.json',
                'ddv_Data/StreamingAssets/itemlist/Scene.json']]
    critical.extend(aa.glob('catalog*'))
    critical.extend(p for p in aa.rglob('*') if p.is_file() and any(t in p.name.lower() for t in ['halloween', 'hauntedmansion', 'witchhouse', 'floatingfestival']))
    layouts = game / 'ddv_Data/StreamingAssets/SceneLayouts/OffGridBuildings/EventFloatingIslands/Halloween2025'
    critical.extend(p for p in layouts.rglob('*') if p.is_file())
    if not layouts.is_dir() or not (aa / 'win/eventfloatingisland-efi_halloween_main_scenes_all.bundle').is_file():
        raise ValueError('Required island assets missing')
    hashes = {}
    for path in sorted(set(critical)):
        with path.open('rb') as stream:
            hashes[path.relative_to(game).as_posix()] = file_digest(stream, 'sha256').hexdigest()
    inventory = {p.relative_to(game).as_posix(): p.stat().st_size for p in sorted(aa.rglob('*')) if p.is_file()}
    result = {'schema': 1, 'build': EXPECTED_BUILD, 'hashes': hashes, 'assetInventory': inventory}
    output = Path(__file__).resolve().parent / 'manifest.json'
    output.write_text(json.dumps(result, separators=(',', ':')), encoding='utf-8')
    print(f'Pinned {len(hashes)} hashes and {len(inventory)} addressable files')


if __name__ == '__main__':
    build(sys.argv[1])
