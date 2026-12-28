// Small Windows GUI entry point. No shell, no external arguments to execute.
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
class StartNileFinReports {
    [STAThread]
    static int Main(string[] args) {
        string home = AppDomain.CurrentDomain.BaseDirectory;
        string executable = Path.Combine(home, "runtime", "NileFinReports.exe");
        if (!File.Exists(executable)) {
            MessageBox.Show("Extract the entire NileFinReports archive before starting.\nفك ضغط الحزمة بالكامل قبل التشغيل.", "NileFinReports");
            return 1;
        }
        try {
            bool check = args.Length == 1 && args[0] == "--self-test";
            if (args.Length != 0 && !check) return 2;
            var info = new ProcessStartInfo(executable, check ? "--version" : "--launcher");
            info.WorkingDirectory = home;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            using (var child = Process.Start(info)) {
                if (check) { if (!child.WaitForExit(30000)) { child.Kill(); return 3; } return child.ExitCode; }
            }
            return 0;
        } catch (Exception e) {
            MessageBox.Show(e.Message, "NileFinReports");return 1;
        }
    }
}
