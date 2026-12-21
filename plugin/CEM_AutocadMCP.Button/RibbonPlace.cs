using System;
using System.Collections.Generic;
using System.Linq;

namespace CEM_AutocadMCP.Button
{
    /// <summary>A tab the ribbon has: its id, its title, the ids of its panels, and the tab itself.</summary>
    public sealed class TabFound
    {
        public TabFound(string? id, string? title, IEnumerable<string?> panelIds, object tab)
        {
            Id = id;
            Title = title;
            PanelIds = panelIds.ToArray();
            Tab = tab;
        }

        public string? Id { get; }
        public string? Title { get; }
        public IReadOnlyCollection<string?> PanelIds { get; }
        public object Tab { get; }
    }

    /// <summary>What placing the panel needs of the ribbon: <see cref="AutocadRibbon"/>'s in AutoCAD, a test's own in the tests.</summary>
    public interface IRibbon
    {
        /// <summary>Null while there is no ribbon.</summary>
        IReadOnlyList<TabFound>? Tabs { get; }

        /// <summary>Adds the panel to this tab, or to a new Cemengal tab when null.</summary>
        void AddPanel(object? tab);
    }

    /// <summary>
    /// Where the panel goes: in the one Cemengal tab, whoever made it, once. The ids and the rules are the ones of
    /// CEM_AutocadAPI and CEM_Civil3DMCP, so that the three share the tab. It names no type of AutoCAD, so it is tested without it.
    /// </summary>
    public static class RibbonPlace
    {
        public const string ButtonName = "CEM_AutocadMCP";
        public const string TabId = "ID_CEM_Tab";
        public const string TabTitle = "Cemengal";
        public const string PanelId = "ID_CEM_Panel_AutocadMCP";
        public const string PanelTitle = "CEM_AI";

        /// <summary>False: there is no ribbon yet. With the panel already there, it changes nothing.</summary>
        public static bool Put(IRibbon ribbon)
        {
            var tabs = ribbon.Tabs;
            if (tabs == null) return false;
            if (tabs.Any(tab => tab.PanelIds.Contains(PanelId))) return true;
            var cemengal = tabs.FirstOrDefault(tab => tab.Id == TabId)
                ?? tabs.FirstOrDefault(tab => string.Equals(tab.Title?.Trim(), TabTitle, StringComparison.OrdinalIgnoreCase));
            ribbon.AddPanel(cemengal?.Tab);
            return true;
        }
    }
}
