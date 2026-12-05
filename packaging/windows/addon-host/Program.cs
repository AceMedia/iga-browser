using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using System.Text;
using System.Text.Json;

internal static class Program
{
    private sealed class BrowserWindow : Form
    {
        protected override bool ShowWithoutActivation => true;
    }

    private sealed record Command(string kind, string? value, int? dialog = null, bool accepted = false);

    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length != 1) return 2;
        Console.InputEncoding = Encoding.UTF8;
        ApplicationConfiguration.Initialize();
        using var window = new BrowserWindow
        {
            ShowInTaskbar = false,
            FormBorderStyle = FormBorderStyle.None,
            StartPosition = FormStartPosition.Manual,
            Location = new Point(-30000, -30000)
        };
        using var browser = new WebView2 { Dock = DockStyle.Fill };
        window.Controls.Add(browser);
        int status = 0;

        void Send(object data) => Console.WriteLine(JsonSerializer.Serialize(data));

        window.Shown += async (_, _) =>
        {
            try
            {
                string profile = Path.GetFullPath(args[0]);
                var options = new CoreWebView2EnvironmentOptions { AreBrowserExtensionsEnabled = true };
                var environment = await CoreWebView2Environment.CreateAsync(null, profile, options);
                await browser.EnsureCoreWebView2Async(environment);
                var page = browser.CoreWebView2;
                string registry = Path.Combine(profile, "iga-addons.json");
                var managed = File.Exists(registry)
                    ? JsonSerializer.Deserialize<Dictionary<string, string>>(File.ReadAllText(registry)) ?? new()
                    : new Dictionary<string, string>();
                var popups = new Dictionary<string, Uri>();
                foreach (var addon in managed)
                {
                    if (File.Exists(Path.Combine(addon.Value, "manifest.json")) &&
                            ReadPopup(addon.Value, addon.Key) is Uri popup)
                        popups[addon.Key] = popup;
                }
                page.Settings.AreHostObjectsAllowed = false;
                page.Settings.IsWebMessageEnabled = false;
                page.Settings.IsStatusBarEnabled = false;
                page.Settings.AreDefaultContextMenusEnabled = true;
                page.Settings.AreDefaultScriptDialogsEnabled = false;
                int dialogSequence = 0;
                (int id, CoreWebView2ScriptDialogOpeningEventArgs args, CoreWebView2Deferral deferral)? pendingDialog = null;
                page.ScriptDialogOpening += (_, e) =>
                {
                    if (pendingDialog is not null) return;
                    var request = (id: ++dialogSequence, args: e, deferral: e.GetDeferral());
                    pendingDialog = request;
                    Send(new { kind = "script_dialog", dialog = request.id, type = e.Kind.ToString(),
                               url = e.Uri, message = e.Message, text = e.DefaultText });
                };
                void CompleteDialog(Command? response)
                {
                    if (pendingDialog is not { } request || (response is not null && response.dialog != request.id))
                        return;
                    pendingDialog = null;
                    try
                    {
                        if (response?.accepted == true)
                        {
                            if (request.args.Kind == CoreWebView2ScriptDialogKind.Prompt)
                                request.args.ResultText = response.value ?? "";
                            request.args.Accept();
                        }
                    }
                    finally
                    {
                        request.deferral.Complete();
                    }
                }
                page.NavigationStarting += (_, e) =>
                {
                    bool registeredPopup = popups.Values.Any(popup => e.Uri == popup.AbsoluteUri);
                    e.Cancel = !CanBrowse(e.Uri) && !registeredPopup && e.Uri != "about:blank";
                    if (e.Cancel && IsOnion(e.Uri)) Send(new { kind = "onion", url = e.Uri });
                };
                page.NewWindowRequested += (_, e) =>
                {
                    e.Handled = true;
                    if (CanBrowse(e.Uri) || IsOnion(e.Uri)) Send(new { kind = "new_tab", url = e.Uri });
                };
                page.NavigationCompleted += (_, e) => Send(new { kind = "loaded", success = e.IsSuccess });
                void PageState() => Send(new {
                    kind = "page", title = page.DocumentTitle, url = page.Source,
                    back = page.CanGoBack, forward = page.CanGoForward
                });
                page.SourceChanged += (_, _) => PageState();
                page.HistoryChanged += (_, _) => PageState();
                page.DocumentTitleChanged += (_, _) => PageState();
                page.ProcessFailed += (_, e) => Send(new { kind = "error", message = "Browser process " + e.ProcessFailedKind });
                Send(new { kind = "ready", handle = window.Handle.ToInt64(), runtime = environment.BrowserVersionString });
                try
                {
                    await ReadCommands(page, window, registry, managed, popups, Send, CompleteDialog);
                }
                finally
                {
                    CompleteDialog(null);
                }
            }
            catch (Exception error)
            {
                Send(new { kind = "error", message = error.Message });
                status = 1;
            }
            finally
            {
                if (!window.IsDisposed) window.Close();
            }
        };
        Application.Run(window);
        return status;
    }

    private static async Task ReadCommands(CoreWebView2 page, Form window, string registry,
        Dictionary<string, string> managed, Dictionary<string, Uri> popups, Action<object> send,
        Action<Command> completeDialog)
    {
        void SaveRegistry()
        {
            string temporary = registry + ".pending";
            File.WriteAllText(temporary, JsonSerializer.Serialize(managed));
            File.Move(temporary, registry, overwrite: true);
        }

        while (!window.IsDisposed)
        {
            string? line = await Task.Run(Console.ReadLine);
            if (line is null || line.Length > 65536) return;
            try
            {
                var command = JsonSerializer.Deserialize<Command>(line);
                if (command is null || command.kind == "close") return;
                switch (command.kind)
                {
                    case "script_reply":
                        completeDialog(command);
                        break;
                    case "navigate" when CanBrowse(command.value):
                        page.Navigate(command.value!);
                        break;
                    case "back":
                        if (page.CanGoBack) page.GoBack();
                        break;
                    case "forward":
                        if (page.CanGoForward) page.GoForward();
                        break;
                    case "reload":
                        page.Reload();
                        break;
                    case "extensions":
                        await SendExtensions(page, managed, send);
                        break;
                    case "install" when command.value is not null:
                        string directory = Path.GetFullPath(command.value);
                        var installed = await page.Profile.AddBrowserExtensionAsync(directory);
                        managed[installed.Id] = directory;
                        SaveRegistry();
                        if (ReadPopup(directory, installed.Id) is Uri installedPopup)
                            popups[installed.Id] = installedPopup;
                        await SendExtensions(page, managed, send);
                        break;
                    case "popup" when command.value is not null && popups.TryGetValue(command.value, out Uri? popup):
                        page.Navigate(popup.AbsoluteUri);
                        break;
                    case "toggle" or "remove" when command.value is not null && managed.ContainsKey(command.value):
                        var extensions = await page.Profile.GetBrowserExtensionsAsync();
                        var extension = extensions.FirstOrDefault(item => item.Id == command.value);
                        if (extension is not null && command.kind == "toggle")
                            await extension.EnableAsync(!extension.IsEnabled);
                        else if (extension is not null)
                        {
                            await extension.RemoveAsync();
                            managed.Remove(command.value);
                            popups.Remove(command.value);
                            SaveRegistry();
                        }
                        await SendExtensions(page, managed, send);
                        break;
                    default:
                        send(new { kind = "error", message = "Unknown browser action" });
                        break;
                }
            }
            catch (Exception error)
            {
                send(new { kind = "error", message = error.Message });
            }
        }
    }

    private static async Task SendExtensions(CoreWebView2 page, Dictionary<string, string> managed, Action<object> send)
    {
        var extensions = await page.Profile.GetBrowserExtensionsAsync();
        send(new { kind = "extensions", entries = extensions.Where(item => managed.ContainsKey(item.Id))
            .Select(item => new { item.Id, item.Name, item.IsEnabled }) });
    }

    private static Uri? ReadPopup(string directory, string id)
    {
        using var manifest = JsonDocument.Parse(File.ReadAllText(Path.Combine(directory, "manifest.json")));
        var root = manifest.RootElement;
        if (!root.TryGetProperty("action", out JsonElement action) &&
                !root.TryGetProperty("browser_action", out action)) return null;
        if (!action.TryGetProperty("default_popup", out JsonElement entry) ||
                entry.GetString() is not { Length: > 0 } path) return null;
        var origin = new Uri($"chrome-extension://{id}/");
        return Uri.TryCreate(origin, path, out Uri? popup) &&
            popup.Scheme == origin.Scheme && popup.Host == origin.Host ? popup : null;
    }

    private static bool CanBrowse(string? address) =>
        Uri.TryCreate(address, UriKind.Absolute, out var uri) && uri.Scheme is "http" or "https" &&
        uri.UserInfo.Length == 0 && !IsOnion(address);

    private static bool IsOnion(string? address) =>
        Uri.TryCreate(address, UriKind.Absolute, out var uri) && uri.Scheme is "http" or "https" &&
        (uri.IdnHost.TrimEnd('.').EndsWith(".onion", StringComparison.OrdinalIgnoreCase) ||
         uri.IdnHost.TrimEnd('.').Equals("onion", StringComparison.OrdinalIgnoreCase));
}
