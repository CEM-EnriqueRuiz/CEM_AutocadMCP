using System;
using System.Collections.Generic;
using System.IO;
using CEM_AutocadMCP.Button;
using Xunit;

namespace CEM_AutocadMCP.ButtonTests;

/// <summary>What pressing the button does: it opens the connector's shortcut and nothing else.</summary>
public sealed class ConnectorShortcutTests : IDisposable
{
    private readonly string _folder = Directory.CreateTempSubdirectory("CEM_AutocadMCP.Button.Tests").FullName;

    public void Dispose() => Directory.Delete(_folder, recursive: true);

    private string Shortcut(bool there)
    {
        var path = Path.Combine(_folder, "CEM_AutocadMCP.lnk");
        if (there) File.WriteAllText(path, "");
        return path;
    }

    [Fact]
    public void It_is_the_one_the_setup_leaves_in_the_start_menu() =>
        Assert.Equal(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "CEM_AutocadMCP.lnk"), ConnectorShortcut.Location);

    [Fact]
    public void A_press_opens_it_and_says_nothing()
    {
        var opened = new List<string>();
        var shortcut = Shortcut(there: true);
        Assert.Null(ConnectorShortcut.Press(shortcut, opened.Add));
        Assert.Equal([shortcut], opened);
    }

    [Fact]
    public void Without_it_the_person_is_told_how_to_get_it()
    {
        var opened = new List<string>();
        Assert.Contains("setup_claude.ps1", ConnectorShortcut.Press(Shortcut(there: false), opened.Add));
        Assert.Empty(opened);
    }

    [Fact]
    public void One_that_cannot_be_opened_is_told_and_never_thrown_into_autocad() =>
        Assert.Contains("no se ha podido abrir: roto", ConnectorShortcut.Press(Shortcut(there: true), _ => throw new InvalidOperationException("roto")));
}
