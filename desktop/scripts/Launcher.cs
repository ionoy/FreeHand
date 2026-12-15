using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Freehand")]
[assembly: AssemblyProduct("Freehand")]

static class Launcher
{
    static int Main()
    {
        try
        {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            string target = Path.Combine(root, File.ReadAllText(Path.Combine(root, "Freehand.latest")));
            var start = new ProcessStartInfo(target) {
                WorkingDirectory = Path.GetDirectoryName(target), UseShellExecute = false
            };
            start.EnvironmentVariables["FREEHAND_LAUNCHER"] = Application.ExecutablePath;
            Process.Start(start);
            return 0;
        }
        catch (Exception error)
        {
            MessageBox.Show("Could not start the latest build. Run npm run app in desktop to rebuild it.\n\n"
                + error.Message, "Freehand", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
