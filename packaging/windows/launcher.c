#define UNICODE
#define _UNICODE
#include <windows.h>
#include <wchar.h>
#include <string.h>

static const wchar_t *runtime_slot(const wchar_t *root)
{
    wchar_t marker[32768];
    char bytes[10];
    DWORD read = 0;
    if (swprintf_s(marker, ARRAYSIZE(marker), L"%ls\\active-runtime.txt", root) < 0)
        return L"runtime";
    HANDLE file = CreateFileW(marker, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_DELETE,
                              NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE)
        return L"runtime";
    BOOL ok = ReadFile(file, bytes, sizeof(bytes), &read, NULL);
    CloseHandle(file);
    if (ok && read == 9 && memcmp(bytes, "runtime-", 8) == 0) {
        if (bytes[8] == 'a')
            return L"runtime-a";
        if (bytes[8] == 'b')
            return L"runtime-b";
    }
    return L"runtime";
}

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
    const wchar_t *slot = runtime_slot(root);
    if (swprintf_s(python, ARRAYSIZE(python), L"%ls\\%ls\\pythonw.exe", root, slot) < 0 ||
        swprintf_s(command, ARRAYSIZE(command), L"\"%ls\" \"%ls\\%ls\\launcher.py\" %ls",
                   python, root, slot, args) < 0)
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
