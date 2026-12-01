#define UNICODE
#define _UNICODE
#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR args, int show)
{
    wchar_t root[32768], python[32768], command[32768];
    STARTUPINFOW startup = { sizeof(startup) };
    PROCESS_INFORMATION process = {0};
    DWORD exit_code = 1;
    DWORD size = GetModuleFileNameW(NULL, root, ARRAYSIZE(root));
    if (!size || size >= ARRAYSIZE(root))
        goto failed;
    wchar_t *slash = wcsrchr(root, L'\\');
    if (!slash)
        goto failed;
    *slash = L'\0';
    if (swprintf_s(python, ARRAYSIZE(python), L"%ls\\runtime\\pythonw.exe", root) < 0 ||
        swprintf_s(command, ARRAYSIZE(command), L"\"%ls\" \"%ls\\runtime\\launcher.py\" %ls",
                   python, root, args) < 0)
        goto failed;
    if (!CreateProcessW(python, command, NULL, NULL, FALSE, 0, NULL, root, &startup, &process))
        goto failed;
    CloseHandle(process.hThread);
    if (wcscmp(args, L"--smoke-test") == 0) {
        WaitForSingleObject(process.hProcess, INFINITE);
        GetExitCodeProcess(process.hProcess, &exit_code);
    } else {
        exit_code = 0;
    }
    CloseHandle(process.hProcess);
    return (int) exit_code;

failed:
    if (wcscmp(args, L"--smoke-test") != 0)
        MessageBoxW(NULL, L"IGA could not start. Reinstall IGA and try again.", L"IGA Browser", MB_ICONERROR);
    return 1;
}
