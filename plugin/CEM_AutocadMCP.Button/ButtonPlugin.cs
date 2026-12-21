using System.Runtime.CompilerServices;
using Autodesk.AutoCAD.Runtime;

[assembly: ExtensionApplication(typeof(CEM_AutocadMCP.Button.ButtonPlugin))]
[assembly: CommandClass(typeof(CEM_AutocadMCP.Button.ButtonPlugin))] // no commands: AutoCAD does not search every type for them

namespace CEM_AutocadMCP.Button
{
    /// <summary>
    /// What AutoCAD loads as it starts, from the bundle CEM_AutocadMCP.bundle: it only adds the button. Nothing is opened, read or
    /// signed in until the person presses it, and everything else is the connector's, outside AutoCAD.
    /// </summary>
    public sealed class ButtonPlugin : IExtensionApplication
    {
        public void Initialize() => AutocadRibbon.Guarded(Start);

        public void Terminate()
        {
        }

        /// <summary>Never inlined: an AutoCAD without the ribbon's DLLs fails here, inside the guard.</summary>
        [MethodImpl(MethodImplOptions.NoInlining)]
        private static void Start() => AutocadRibbon.Start();
    }
}
