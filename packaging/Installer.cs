using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

internal sealed class InstallerForm : Form
{
    private readonly Label detail;
    private readonly Label status;
    private readonly ProgressBar progress;
    private readonly Button closeButton;

    [STAThread]
    private static void Main(string[] args)
    {
        if (Array.Exists(args, a => string.Equals(a, "--self-test-package", StringComparison.OrdinalIgnoreCase)))
        {
            Environment.ExitCode = RunPackageSelfTest();
            return;
        }
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new InstallerForm());
    }

    private InstallerForm()
    {
        Text = "Iniciando TabulaSUS";
        Icon = System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath) ?? SystemIcons.Application;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        MinimizeBox = true;
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(640, 420);
        Font = new Font("Segoe UI", 9F);
        BackColor = Color.FromArgb(243, 247, 252);

        Panel header = new Panel { Left = 0, Top = 0, Width = 640, Height = 113, BackColor = Color.FromArgb(27, 54, 84) };
        int[,] mark = { { 0, 0 }, { 1, 0 }, { 2, 0 }, { 1, 1 }, { 1, 2 } };
        Color[] blues = { Color.FromArgb(91, 157, 237), Color.FromArgb(124, 184, 248), Color.FromArgb(61, 136, 228), Color.FromArgb(169, 205, 248), Color.FromArgb(78, 150, 238) };
        for (int i = 0; i < mark.GetLength(0); i++)
            header.Controls.Add(new Panel { Left = 29 + mark[i, 0] * 10, Top = 27 + mark[i, 1] * 10, Width = 8, Height = 8, BackColor = blues[i] });
        header.Controls.Add(new Label { Left = 76, Top = 23, Width = 480, Height = 32, Text = "TabulaSUS para Windows", ForeColor = Color.White, Font = new Font("Segoe UI Semibold", 18F) });
        header.Controls.Add(new Label { Left = 29, Top = 78, Width = 560, Height = 20, Text = "Um aplicativo para explorar dados e criar painéis", ForeColor = Color.FromArgb(192, 216, 240), Font = new Font("Segoe UI", 10F) });
        Controls.Add(header);
        Controls.Add(ProductCard(24, "TabulaSUS", "Relatórios oficiais e tabulação de bases do SUS.", false));
        Controls.Add(ProductCard(328, "TabulaStudio", "Painéis com gráficos, tabelas e filtros editáveis.", true));

        detail = new Label { Left = 28, Top = 265, Width = 584, Height = 46, Text = "Preparando TabulaSUS e TabulaStudio para esta conta do Windows.", ForeColor = Color.FromArgb(71, 94, 119), Font = new Font("Segoe UI", 10F) };
        progress = new ProgressBar { Left = 28, Top = 320, Width = 584, Height = 18, Style = ProgressBarStyle.Continuous };
        status = new Label { Left = 28, Top = 347, Width = 584, Height = 24, Text = "Preparando o aplicativo…", ForeColor = Color.FromArgb(27, 54, 84), Font = new Font("Segoe UI", 9F, FontStyle.Bold) };
        closeButton = new Button { Left = 482, Top = 378, Width = 130, Height = 34, Text = "Fechar", Visible = false, FlatStyle = FlatStyle.Flat, BackColor = Color.White, ForeColor = Color.FromArgb(48, 76, 102) };
        closeButton.FlatAppearance.BorderColor = Color.FromArgb(209, 223, 237);
        closeButton.Click += delegate { Close(); };
        Controls.Add(detail); Controls.Add(progress); Controls.Add(status); Controls.Add(closeButton);
        Shown += delegate { BeginInstall(); };
    }

    private static Panel ProductCard(int left, string title, string description, bool studio)
    {
        Panel card = new Panel { Left = left, Top = 133, Width = 288, Height = 115, BackColor = Color.White, BorderStyle = BorderStyle.FixedSingle };
        card.Controls.Add(new Panel { Left = 0, Top = 0, Width = 288, Height = 3, BackColor = studio ? Color.FromArgb(81, 151, 232) : Color.FromArgb(45, 112, 218) });
        int[,] squares = studio ? new int[,] { { 0, 0 }, { 1, 0 }, { 0, 1 }, { 1, 1 } }
                                : new int[,] { { 0, 0 }, { 1, 0 }, { 2, 0 }, { 1, 1 }, { 1, 2 } };
        for (int i = 0; i < squares.GetLength(0); i++)
            card.Controls.Add(new Panel { Left = 16 + squares[i, 0] * 9, Top = 15 + squares[i, 1] * 9, Width = 7, Height = 7, BackColor = Color.FromArgb(62 + i * 13, 132 + i * 9, 224 + i * 5) });
        card.Controls.Add(new Label { Left = 54, Top = 16, Width = 216, Height = 24, Text = title, ForeColor = Color.FromArgb(27, 54, 84), Font = new Font("Segoe UI", 11F, FontStyle.Bold) });
        card.Controls.Add(new Label { Left = 16, Top = 50, Width = 254, Height = 53, Text = description, ForeColor = Color.FromArgb(83, 105, 129), Font = new Font("Segoe UI", 9F) });
        return card;
    }

    private void BeginInstall()
    {
        status.Text = "Preparando os arquivos do TabulaSUS…";
        BackgroundWorker worker = new BackgroundWorker();
        worker.WorkerReportsProgress = true;
        worker.DoWork += delegate(object sender, DoWorkEventArgs e) { InstallPayload((BackgroundWorker)sender); };
        worker.ProgressChanged += delegate(object sender, ProgressChangedEventArgs e)
        {
            progress.Value = Math.Max(0, Math.Min(100, e.ProgressPercentage));
            status.Text = e.UserState as string ?? "Instalando…";
        };
        worker.RunWorkerCompleted += delegate(object sender, RunWorkerCompletedEventArgs e)
        {
            if (e.Error != null)
            {
                status.Text = "Não foi possível preparar o TabulaSUS.";
                detail.Text = "Confira se há espaço livre no computador e tente executar este arquivo novamente.";
                closeButton.Visible = true;
                MessageBox.Show("Não foi possível preparar o TabulaSUS.\n\n" + e.Error.Message, "TabulaSUS", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }
            progress.Value = 100;
            status.Text = "Abrindo o TabulaSUS…";
            detail.Text = "O aplicativo está pronto. Esta janela fechará quando o TabulaSUS abrir no navegador.";
            try
            {
                Process.Start(new ProcessStartInfo(Path.Combine(InstallDirectory, "SPPtab.exe")) { UseShellExecute = true });
                Close();
            }
            catch (Exception ex)
            {
                status.Text = "O TabulaSUS foi preparado, mas não abriu automaticamente.";
                detail.Text = "Use o atalho do TabulaSUS criado na Área de Trabalho.\n" + ex.Message;
                closeButton.Visible = true;
                MessageBox.Show("O TabulaSUS foi preparado. Use o atalho criado na Área de Trabalho para abri-lo.\n\n" + ex.Message, "TabulaSUS", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        };
        worker.RunWorkerAsync();
    }

    private static string InstallDirectory
    {
        get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "SPPtab"); }
    }

    private static string DataDirectory
    {
        get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "SPPtab", "data"); }
    }

    private static void InstallPayload(BackgroundWorker worker)
    {
        Directory.CreateDirectory(InstallDirectory);
        Directory.CreateDirectory(DataDirectory);
        ExtractPayload(InstallDirectory, worker);
        worker.ReportProgress(94, "Criando atalhos…");
        CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "SPPtab.lnk"));
        string startMenu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.StartMenu), "Programs", "SPPtab");
        Directory.CreateDirectory(startMenu);
        CreateShortcut(Path.Combine(startMenu, "SPPtab.lnk"));
        File.WriteAllText(Path.Combine(InstallDirectory, "LEIA-ME.txt"),
            "TabulaSUS\r\n\r\n" +
            "Use o atalho TabulaSUS. O TabulaStudio já vem incluído e recebe atualizações junto com o TabulaSUS. Confira as atualizações na janela inicial e clique em Abrir TabulaSUS para abrir o navegador.\r\n" +
            "O app busca bases e definições oficiais pela internet. Arquivos e resultados ficam em %LOCALAPPDATA%\\SPPtab\\data.\r\n" +
            "O X recolhe a janela para a bandeja. Para desligar o serviço local, clique em Encerrar na janela ou no ícone perto do relógio.\r\n", System.Text.Encoding.UTF8);
        worker.ReportProgress(100, "Pronto.");
    }

    private static void ExtractPayload(string targetDirectory, BackgroundWorker worker)
    {
        using (Stream source = Assembly.GetExecutingAssembly().GetManifestResourceStream("SPPtab.Payload.zip"))
        {
            if (source == null) throw new InvalidOperationException("O pacote de instalação está incompleto.");
            using (ZipArchive archive = new ZipArchive(source, ZipArchiveMode.Read, false))
            {
                int total = Math.Max(1, archive.Entries.Count);
                for (int i = 0; i < archive.Entries.Count; i++)
                {
                    ZipArchiveEntry entry = archive.Entries[i];
                    string relative = entry.FullName.Replace('/', Path.DirectorySeparatorChar).Replace('\\', Path.DirectorySeparatorChar);
                    string destination = Path.GetFullPath(Path.Combine(targetDirectory, relative));
                    string root = targetDirectory.TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
                    if (!destination.StartsWith(root, StringComparison.OrdinalIgnoreCase)) throw new InvalidOperationException("O instalador contém um caminho inválido.");
                    if (entry.FullName.EndsWith("/", StringComparison.Ordinal) || entry.FullName.EndsWith("\\", StringComparison.Ordinal))
                        Directory.CreateDirectory(destination);
                    else
                    {
                        string parent = Path.GetDirectoryName(destination);
                        if (!Directory.Exists(parent)) Directory.CreateDirectory(parent);
                        using (Stream input = entry.Open())
                        using (FileStream output = new FileStream(destination, FileMode.Create, FileAccess.Write, FileShare.None)) input.CopyTo(output);
                    }
                    if (worker != null && i % 12 == 0) worker.ReportProgress((i + 1) * 92 / total, "Copiando arquivos do app…");
                }
            }
        }
    }

    private static int RunPackageSelfTest()
    {
        string testRoot = Path.Combine(Path.GetTempPath(), "TabWin2-package-test-" + Guid.NewGuid().ToString("N"));
        string logPath = Path.Combine(Path.GetTempPath(), "TabWin2-installer-selftest.log");
        try
        {
            Directory.CreateDirectory(testRoot);
            ExtractPayload(testRoot, null);
            ProcessStartInfo start = new ProcessStartInfo(Path.Combine(testRoot, "SPPtab.exe"), "--self-test");
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            using (Process process = Process.Start(start))
            {
                if (process == null || !process.WaitForExit(45000)) throw new InvalidOperationException("O teste do app extraído excedeu 45 segundos.");
                string appLog = Path.Combine(Path.GetTempPath(), "TabWin2-selftest.log");
                string result = File.Exists(appLog) ? File.ReadAllText(appLog) : "O iniciador não retornou o resultado do teste.";
                if (process.ExitCode != 0) throw new InvalidOperationException(result);
                File.WriteAllText(logPath, "OK: instalador abriu, extraiu os arquivos e iniciou a cópia portátil.\r\n" + result);
                return 0;
            }
        }
        catch (Exception ex)
        {
            File.WriteAllText(logPath, "FALHA: " + ex.Message);
            return 1;
        }
        finally
        {
            try { if (Directory.Exists(testRoot)) Directory.Delete(testRoot, true); } catch { }
        }
    }

    private static void CreateShortcut(string path)
    {
        Type shellType = Type.GetTypeFromProgID("WScript.Shell");
        if (shellType == null) throw new InvalidOperationException("O Windows não permitiu criar o atalho.");
        object shell = Activator.CreateInstance(shellType);
        object shortcut = shellType.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { path });
        Type shortcutType = shortcut.GetType();
        shortcutType.InvokeMember("TargetPath", BindingFlags.SetProperty, null, shortcut, new object[] { Path.Combine(InstallDirectory, "SPPtab.exe") });
        shortcutType.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, shortcut, new object[] { InstallDirectory });
        shortcutType.InvokeMember("Description", BindingFlags.SetProperty, null, shortcut, new object[] { "TabulaSUS — aplicativo de tabulação local" });
        shortcutType.InvokeMember("IconLocation", BindingFlags.SetProperty, null, shortcut, new object[] { Path.Combine(InstallDirectory, "SPPtab.exe") + ",0" });
        shortcutType.InvokeMember("Save", BindingFlags.InvokeMethod, null, shortcut, null);
    }
}
