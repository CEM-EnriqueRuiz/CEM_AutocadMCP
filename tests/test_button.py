"""The button in AutoCAD's ribbon (plugin/, CEMENGAL/CEM_Workspace#76): what its bundle says, and how setup_claude.ps1 puts it
in its place. What it does once loaded has its own tests, in C# (plugin/CEM_AutocadMCP.Button.Tests)."""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from autocad_mcp.profile import AUTOCAD
from autocad_mcp.program import PROGRAM
from test_setup_prune import POWERSHELL, run_blocks, write

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
PROJECT = PLUGIN / "CEM_AutocadMCP.Button" / "CEM_AutocadMCP.Button.csproj"
FRAMEWORKS = ("net48", "net8.0-windows", "net10.0-windows")
DLL = "CEM_AutocadMCP.Button.dll"


def components():
    """What each AutoCAD loads: (platform, oldest, newest, the DLL's framework)."""
    found = []
    for each in ET.parse(PLUGIN / "PackageContents.xml").getroot().findall("Components"):
        needs, (entry,) = each.find("RuntimeRequirements"), each.findall("ComponentEntry")
        folder, dll = re.fullmatch(r"\./Contents/([^/]+)/([^/]+)", entry.get("ModuleName")).groups()
        assert dll == DLL and entry.get("LoadOnAutoCADStartup") == "True"
        found.append((needs.get("Platform"), needs.get("SeriesMin"), needs.get("SeriesMax"), folder))
    return found


def test_each_autocad_loads_the_build_for_its_own_net():
    """A DLL for a newer .NET is not loaded at all. Civil 3D 2027 has no button of this one: it is in CEM_Civil3DMCP."""
    assert components() == [
        ("AutoCAD*", "R24.3", "R24.3", "net48"),
        ("AutoCAD*", "R25.0", "R25.1", "net8.0-windows"),
        ("AutoCAD", "R26.0", "R26.0", "net10.0-windows"),
    ]


def test_the_project_makes_those_builds_and_copies_nothing_of_autodesks():
    project = ET.parse(PROJECT).getroot()
    assert tuple(project.findtext("PropertyGroup/TargetFrameworks").split(";")) == FRAMEWORKS
    (autodesk,) = [each for each in project.iter("PackageReference")]
    assert (autodesk.get("Include"), autodesk.get("ExcludeAssets")) == ("AutoCAD.NET", "runtime")
    assert project.findtext("PropertyGroup/Version") == ET.parse(PLUGIN / "PackageContents.xml").getroot().get("AppVersion")


def test_the_button_opens_the_shortcut_the_setup_leaves():
    code = (PLUGIN / "CEM_AutocadMCP.Button" / "RibbonPlace.cs").read_text(encoding="utf-8")
    name = re.search(r'ButtonName = "(.+)"', code).group(1)
    assert name == AUTOCAD.button and f'"{name}.lnk"' in (PLUGIN.parent / "setup_claude.ps1").read_text(encoding="utf-8-sig")


def test_whoever_has_to_sign_in_is_told_where_the_button_is():
    for said in (AUTOCAD.sign_in, AUTOCAD.sign_in_again):
        assert "press CEM_AutocadMCP (Cemengal tab, CEM_AI panel" in said and "Start menu" in said  # Civil 3D 2027 has no button


def test_closing_says_that_an_export_is_lost():
    assert "exportación" in PROGRAM.lost_on_close


# setup_claude.ps1


DOTNET = """@echo off
for %%f in (net48 net8.0-windows net10.0-windows) do (
  mkdir "%~dp0plugin\\CEM_AutocadMCP.Button\\bin\\Release\\%%f" 2>nul
  echo built> "%~dp0plugin\\CEM_AutocadMCP.Button\\bin\\Release\\%%f\\CEM_AutocadMCP.Button.dll"
  echo not ours> "%~dp0plugin\\CEM_AutocadMCP.Button\\bin\\Release\\%%f\\AcMgd.dll"
)
exit /b {code}
"""


def install(folder, dotnet_code=0, with_dotnet=True, before=""):
    """The setup's own step, with a `dotnet` of the test's."""
    write(folder / "plugin" / "PackageContents.xml", 5, 0)
    (folder / "dotnet.cmd").write_text(DOTNET.replace("{code}", str(dotnet_code)), encoding="ascii")
    bundle = folder / "ApplicationPlugins" / "CEM_AutocadMCP.bundle"
    dotnet = folder / "dotnet.cmd" if with_dotnet else ""
    done = run_blocks(f"$ErrorActionPreference = 'Stop'\n{before}\nInstall-CemButton -Plugin '{folder / 'plugin'}' -Bundle '{bundle}' -Dotnet '{dotnet}'\n"
                      "Write-Host 'and goes on'", "button")
    assert "and goes on" in done.stdout, done.stderr
    return done.stdout, sorted(path.relative_to(bundle).as_posix() for path in bundle.rglob("*") if path.is_file()) if bundle.exists() else []


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
def test_setup_builds_the_button_and_leaves_only_its_dlls_and_the_manifest(tmp_path):
    said, left = install(tmp_path / "a folder")
    assert left == sorted([*(f"Contents/{framework}/{DLL}" for framework in FRAMEWORKS), "PackageContents.xml"]), said
    assert "start AutoCAD again" in said


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
@pytest.mark.parametrize("given", [{"dotnet_code": 1}, {"with_dotnet": False}])
def test_setup_goes_on_without_the_button_when_it_cannot_be_built(tmp_path, given):
    said, left = install(tmp_path, **given)
    assert left == [] and "without the button" in said and "Start menu" in said


@pytest.mark.skipif(POWERSHELL is None, reason="needs Windows PowerShell")
def test_setup_says_to_close_autocad_when_it_holds_the_button(tmp_path):
    install(tmp_path)
    held = tmp_path / "ApplicationPlugins" / "CEM_AutocadMCP.bundle" / "Contents" / "net48" / DLL
    said, _ = install(tmp_path, before=f"$held = [IO.File]::Open('{held}', 'Open', 'Read', 'Read')")
    assert "without the button" in said and "close AutoCAD" in said
