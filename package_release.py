"""Package an already-built launcher with its README and license notices."""
import argparse
from hashlib import file_digest
from pathlib import Path
import shutil
from zipfile import ZIP_DEFLATED, ZipFile

from core import VERSION


def digest(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=Path('dist'))
    args = parser.parse_args()
    source = Path(__file__).resolve().parent
    output = args.directory.resolve()
    if output == source:
        raise ValueError('Choose a build output directory, not the source directory')
    executable = output / 'HauntedFestivalLauncher.exe'
    if not executable.is_file():
        raise FileNotFoundError('Build HauntedFestivalLauncher.exe first')
    for name in ['README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.txt']:
        shutil.copyfile(source / name, output / name)
    shutil.copytree(source / 'third_party', output / 'third_party', dirs_exist_ok=True)
    files = [executable, *(output / name for name in ['README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.txt'])]
    files.extend(sorted((output / 'third_party').glob('*.txt')))
    archive = output / f'HauntedFestivalLauncher-v{VERSION}-win-x64.zip'
    with ZipFile(archive, 'w', compression=ZIP_DEFLATED, compresslevel=9) as bundle:
        for path in files:
            bundle.write(path, path.relative_to(output).as_posix())
    (output / 'SHA256.txt').write_text(''.join(
        f'{digest(path)}  {path.name}\n' for path in [executable, archive]), encoding='ascii')
    print(archive)
    print((output / 'SHA256.txt').read_text(), end='')


if __name__ == '__main__':
    main()
