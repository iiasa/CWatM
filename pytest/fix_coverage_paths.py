"""
Make the file paths of a coverage.xml relative to the repository root (for the upload to Codecov)

P: is a mapped network drive: coverage.py writes the files as //PDRIVE/SHARE/.../develop/cwatm/... with an empty
<source>, and relative_files = True does not help (the files are outside the folder pytest is started from).
This script writes the files as cwatm/..., the packages as cwatm.<subfolder> and the repository root as <source>.

Use (in the pytest folder, after the pytest run):  python fix_coverage_paths.py coverage.xml
"""

import os
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))    # repository root (pytest/..)


def fix(xmlfile):
    # repository root as written by coverage.py: mapped drive (P:/...) or network path (//PDRIVE/...), any case
    prefixes = {(p.replace("\\", "/").rstrip("/") + "/").lower() for p in (ROOT, os.path.realpath(ROOT))}
    tree = ET.parse(xmlfile, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    root = tree.getroot()
    nfix, nother = 0, 0
    for package in root.iter("package"):
        folders = set()
        for cls in package.iter("class"):
            name = cls.get("filename").replace("\\", "/")
            prefix = next((p for p in prefixes if name.lower().startswith(p)), None)
            if prefix is None and not name.startswith("/") and ":" not in name:
                prefix = ""                                  # already relative (script run twice)
            if prefix is None:
                nother += 1
                continue
            name = name[len(prefix):]
            cls.set("filename", name)
            folders.add(os.path.dirname(name))
            nfix += 1
        if len(folders) == 1:
            package.set("name", folders.pop().replace("/", "."))
    for source in root.iter("source"):
        source.text = ROOT.replace("\\", "/")
    tree.write(xmlfile, encoding="utf-8", xml_declaration=True)
    print(f"{xmlfile}: {nfix} file paths made relative to {ROOT}" + (f", {nother} not in the repository" if nother else ""))
    return nother == 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Use: python fix_coverage_paths.py coverage.xml")
    sys.exit(0 if fix(sys.argv[1]) else 1)
