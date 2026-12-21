using System;
using System.IO;

namespace CEM_AutocadMCP.Button
{
    /// <summary>
    /// The connector's shortcut in the Start menu, which setup_claude.ps1 leaves there. Opening it is all the button does: what
    /// a press means, the sign-in and the dialogs are the connector's, a process of its own (cem_mcp_service/desktop/press.py).
    /// </summary>
    public static class ConnectorShortcut
    {
        public static string Location =>
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), RibbonPlace.ButtonName + ".lnk");

        /// <param name="shortcut">Its full path.</param>
        /// <param name="open">Opens it, as a double click would.</param>
        /// <returns>What to tell the person when it could not be opened; null when it was.</returns>
        public static string? Press(string shortcut, Action<string> open)
        {
            if (!File.Exists(shortcut))
                return $"Falta el acceso directo {RibbonPlace.ButtonName} del menú Inicio. Vuelva a ejecutar setup_claude.ps1 de {RibbonPlace.ButtonName}.";
            try
            {
                open(shortcut);
                return null;
            }
            catch (Exception ex)
            {
                return $"{RibbonPlace.ButtonName} no se ha podido abrir: {ex.Message}";
            }
        }
    }
}
