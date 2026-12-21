using System;
using System.Collections.Generic;
using System.Linq;
using CEM_AutocadMCP.Button;
using Xunit;

namespace CEM_AutocadMCP.ButtonTests;

/// <summary>Where the panel goes, over a ribbon of its own: one Cemengal tab, whoever made it, and one panel in it.</summary>
public class RibbonPlaceTests
{
    private sealed class Tab(string? id, string? title, params string?[] panels)
    {
        public readonly string? Id = id, Title = title;
        public readonly List<string?> Panels = [.. panels];
    }

    private sealed class Ribbon(params Tab[] tabs) : IRibbon
    {
        public readonly List<Tab> All = [.. tabs];
        public bool Exists = true;

        public IReadOnlyList<TabFound>? Tabs => Exists ? [.. All.Select(tab => new TabFound(tab.Id, tab.Title, tab.Panels, tab))] : null;

        public void AddPanel(object? tab)
        {
            if (tab == null) All.Add(new Tab(RibbonPlace.TabId, RibbonPlace.TabTitle, RibbonPlace.PanelId));
            else ((Tab)tab).Panels.Add(RibbonPlace.PanelId);
        }
    }

    [Fact]
    public void Without_a_cemengal_tab_it_makes_one()
    {
        var ribbon = new Ribbon(new Tab("ACAD.ID_TabHome", "Inicio"), new Tab(null, null, [null]));
        Assert.True(RibbonPlace.Put(ribbon));
        Assert.Equal(["Inicio", null, "Cemengal"], ribbon.All.Select(tab => tab.Title));
        Assert.Equal([RibbonPlace.PanelId], ribbon.All[2].Panels);
    }

    [Theory]
    [InlineData("ID_CEM_Tab", "Cemengal")]
    [InlineData("ID_CEM_Tab", "Another title")]
    [InlineData("ANOTHER_ID", "Cemengal")]
    [InlineData(null, " CEMENGAL ")]
    public void A_tab_somebody_made_by_id_or_by_title_gets_the_panel_and_keeps_its_own(string? id, string title)
    {
        var ribbon = new Ribbon(new Tab(null, null), new Tab(id, title, "THEIR_PANEL"));
        RibbonPlace.Put(ribbon);
        Assert.Equal(2, ribbon.All.Count);
        Assert.Equal(["THEIR_PANEL", RibbonPlace.PanelId], ribbon.All[1].Panels);
    }

    [Fact]
    public void The_id_goes_before_the_title()
    {
        var ribbon = new Ribbon(new Tab("ANOTHER_ID", "Cemengal"), new Tab(RibbonPlace.TabId, "Cemengal"));
        RibbonPlace.Put(ribbon);
        Assert.Empty(ribbon.All[0].Panels);
        Assert.Single(ribbon.All[1].Panels);
    }

    [Fact]
    public void Again_it_adds_nothing_wherever_the_panel_is()
    {
        var ribbon = new Ribbon(new Tab("ANOTHER_ID", "Cemengal"));
        RibbonPlace.Put(ribbon);
        ribbon.All.Add(new Tab(RibbonPlace.TabId, RibbonPlace.TabTitle)); // made by somebody later: the panel is already in the other
        Assert.True(RibbonPlace.Put(ribbon));
        Assert.Equal(1, ribbon.All.Sum(tab => tab.Panels.Count));
    }

    [Fact]
    public void Without_a_ribbon_it_says_so_and_a_workspace_that_removed_the_tab_gets_it_back()
    {
        var ribbon = new Ribbon { Exists = false };
        Assert.False(RibbonPlace.Put(ribbon));
        Assert.Empty(ribbon.All);
        ribbon.Exists = true;
        for (var load = 0; load < 2; load++)
        {
            ribbon.All.Clear();
            Assert.True(RibbonPlace.Put(ribbon));
            Assert.Single(ribbon.All);
        }
    }
}
