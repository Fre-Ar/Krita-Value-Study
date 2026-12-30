"""Build the Krita import archive from the repository root."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import re

root = Path(__file__).resolve().parent
desktop = root / 'value_study.desktop'
version = re.search(r'Value Study (\d+\.\d+\.\d+)', desktop.read_text(encoding='utf-8')).group(1)
target = root / 'dist' / ('Value-Study-' + version + '.zip')
target.parent.mkdir(exist_ok=True)
package = root / 'value_study'
with ZipFile(target, 'w', compression=ZIP_DEFLATED) as archive:
    for path in [desktop, root / 'value_study.action', package, *sorted(package.glob('*.py')), package / 'Manual.html']:
        archive.write(path, path.relative_to(root).as_posix())
print(target)
