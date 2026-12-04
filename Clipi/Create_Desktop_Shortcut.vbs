Option Explicit
' Creates the Clipi Desktop shortcut for an installed copy or a source checkout.
Dim fso, shell, appDir, installDir, targetPath, workingDir, iconPath
Dim scriptPath, pythonw, args, desktopPath, shortcut, registryPath

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
appDir = fso.GetParentFolderName(WScript.ScriptFullName)
installDir = ""

' Prefer the registered installed location when this helper is run from Downloads.
On Error Resume Next
registryPath = "HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\Clipi\InstallLocation"
installDir = shell.RegRead(registryPath)
If Err.Number <> 0 Then
    Err.Clear
    registryPath = "HKLM\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Clipi\InstallLocation"
    installDir = shell.RegRead(registryPath)
End If
Err.Clear
On Error GoTo 0

If Len(installDir) > 0 And fso.FileExists(fso.BuildPath(installDir, "Clipi.exe")) Then
    targetPath = fso.BuildPath(installDir, "Clipi.exe")
    workingDir = installDir
    iconPath = fso.BuildPath(installDir, "_internal\assets\clipi.ico")
    If Not fso.FileExists(iconPath) Then iconPath = fso.BuildPath(installDir, "assets\clipi.ico")
ElseIf fso.FileExists(fso.BuildPath(appDir, "Clipi.exe")) Then
    targetPath = fso.BuildPath(appDir, "Clipi.exe")
    workingDir = appDir
    iconPath = fso.BuildPath(appDir, "_internal\assets\clipi.ico")
    If Not fso.FileExists(iconPath) Then iconPath = fso.BuildPath(appDir, "assets\clipi.ico")
Else
    ' Developer/source checkout fallback: use pythonw directly, never cmd.exe.
    scriptPath = fso.BuildPath(appDir, "main.py")
    pythonw = fso.BuildPath(appDir, ".venv\Scripts\pythonw.exe")
    If Not fso.FileExists(pythonw) Then
        pythonw = fso.BuildPath(fso.GetParentFolderName(appDir), ".venv\Scripts\pythonw.exe")
    End If
    If Not fso.FileExists(scriptPath) Or Not fso.FileExists(pythonw) Then
        MsgBox "Clipi is not installed, and the source Python environment was not found." & vbCrLf & _
               "Run the graphical installer.exe first, or prepare the developer environment.", _
               vbExclamation, "Clipi Shortcut Creator"
        WScript.Quit 1
    End If
    targetPath = pythonw
    workingDir = appDir
    iconPath = fso.BuildPath(appDir, "assets\clipi.ico")
    args = Chr(34) & scriptPath & Chr(34)
End If

If Len(args) = 0 Then args = ""
desktopPath = shell.SpecialFolders("Desktop")
Set shortcut = shell.CreateShortcut(fso.BuildPath(desktopPath, "Clipi.lnk"))
shortcut.TargetPath = targetPath
shortcut.Arguments = args
shortcut.WorkingDirectory = workingDir
If fso.FileExists(iconPath) Then shortcut.IconLocation = iconPath & ",0"
shortcut.Description = "Clipi - Advanced AI Video Editor"
shortcut.Save

MsgBox "The Clipi Desktop shortcut has been created successfully.", vbInformation, "Clipi Shortcut Creator"
