using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Autodesk.AutoCAD.Ribbon;
using Autodesk.Windows;
using Application = Autodesk.AutoCAD.ApplicationServices.Application;

namespace CEM_AutocadMCP.Button
{
    /// <summary>
    /// AutoCAD's ribbon, with the button where <see cref="RibbonPlace"/> says. AutoCAD may load this before its ribbon exists,
    /// so it waits for it; and loading a workspace removes the tabs made by code, so the panel goes back after each one.
    /// </summary>
    internal sealed class AutocadRibbon : IRibbon
    {
        private static readonly AutocadRibbon Ribbon = new AutocadRibbon();

        public static void Start()
        {
            // First, so that a panel that fails now is tried again with the next workspace.
            if (RibbonServices.RibbonPaletteSet != null) WatchWorkspaces();
            else RibbonServices.RibbonPaletteSetCreated += OnPaletteCreated;
            if (!RibbonPlace.Put(Ribbon)) ComponentManager.ItemInitialized += OnItemInitialized;
        }

        public IReadOnlyList<TabFound>? Tabs => ComponentManager.Ribbon?.Tabs
            .Select(tab => new TabFound(tab.Id, tab.Title, tab.Panels.Select(panel => panel.Source?.Id), tab)).ToList();

        public void AddPanel(object? tab)
        {
            // The whole panel first: if it fails, no empty tab is left behind.
            var source = new RibbonPanelSource { Id = RibbonPlace.PanelId, Title = RibbonPlace.PanelTitle };
            source.Items.Add(new RibbonButton
            {
                Id = "ID_" + RibbonPlace.ButtonName,
                Text = RibbonPlace.ButtonName,
                ToolTip = "Abre o cierra la conexión de los AutoCAD de este equipo con los agentes de IA.",
                ShowText = true,
                ShowImage = true,
                Size = RibbonItemSize.Large,
                Orientation = Orientation.Vertical,
                Image = Icon(16),
                LargeImage = Icon(32),
                CommandHandler = new PressCommand(),
            });
            var panel = new RibbonPanel { Source = source };
            if (tab is RibbonTab existing)
            {
                existing.Panels.Add(panel);
                return;
            }
            var cemengal = new RibbonTab { Id = RibbonPlace.TabId, Title = RibbonPlace.TabTitle };
            cemengal.Panels.Add(panel);
            ComponentManager.Ribbon.Tabs.Add(cemengal);
        }

        /// <summary>A failure is said on the command line, never thrown into AutoCAD.</summary>
        public static void Guarded(Action action)
        {
            try
            {
                action();
            }
            catch (Exception ex)
            {
                try
                {
                    Application.DocumentManager.MdiActiveDocument?.Editor.WriteMessage(
                        $"\n{RibbonPlace.ButtonName}: no se ha podido poner el botón ({ex.Message}). El conector se abre también desde el menú Inicio.\n");
                }
                catch (Exception)
                {
                    // No command line to say it on: AutoCAD goes on all the same.
                }
            }
        }

        private static void WatchWorkspaces() =>
            RibbonServices.RibbonPaletteSet.WorkspaceLoaded += (_, _) => Guarded(() => RibbonPlace.Put(Ribbon));

        private static void OnPaletteCreated(object? sender, EventArgs e) => Guarded(() =>
        {
            RibbonServices.RibbonPaletteSetCreated -= OnPaletteCreated;
            WatchWorkspaces();
            RibbonPlace.Put(Ribbon);
        });

        private static void OnItemInitialized(object? sender, RibbonItemEventArgs e) => Guarded(() =>
        {
            if (ComponentManager.Ribbon == null) return;
            ComponentManager.ItemInitialized -= OnItemInitialized; // first: a failure is said once, not with every item
            RibbonPlace.Put(Ribbon);
        });

        private static ImageSource Icon(int size)
        {
            using var png = typeof(AutocadRibbon).Assembly.GetManifestResourceStream($"{RibbonPlace.ButtonName}{size}.png")
                ?? throw new InvalidOperationException($"falta el icono de {size} px");
            var image = BitmapFrame.Create(png, BitmapCreateOptions.PreservePixelFormat, BitmapCacheOption.OnLoad);
            image.Freeze();
            return image;
        }

        /// <summary>Runs the press itself, not a command sent to the drawing: with no drawing open there is none to send it to.</summary>
        private sealed class PressCommand : ICommand
        {
            private const int AnyProcess = -1;

            public event EventHandler? CanExecuteChanged { add { } remove { } }

            public bool CanExecute(object? parameter) => true;

            public void Execute(object? parameter)
            {
                var wrong = ConnectorShortcut.Press(ConnectorShortcut.Location, shortcut =>
                {
                    AllowSetForegroundWindow(AnyProcess); // AutoCAD has the focus, and the connector's dialog must come up over it
                    Process.Start(new ProcessStartInfo(shortcut) { UseShellExecute = true })?.Dispose();
                });
                if (wrong != null) Application.ShowAlertDialog(wrong);
            }

            [DllImport("user32.dll")]
            private static extern bool AllowSetForegroundWindow(int processId);
        }
    }
}
