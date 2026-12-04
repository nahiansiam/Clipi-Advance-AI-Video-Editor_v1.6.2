Option Explicit
' Direct, console-free source launcher stored under tools/launchers.
Dim fso, shell, launcherDir, toolsDir, appDir, parentDir, pythonw, scriptPath, commandLine

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
launcherDir = fso.GetParentFolderName(WScript.ScriptFullName)
toolsDir = fso.GetParentFolderName(launcherDir)
appDir = fso.GetParentFolderName(toolsDir)
parentDir = fso.GetParentFolderName(appDir)
scriptPath = fso.BuildPath(appDir, "main.py")
shell.CurrentDirectory = appDir

pythonw = fso.BuildPath(appDir, ".venv\Scripts\pythonw.exe")
If Not fso.FileExists(pythonw) Then
    pythonw = fso.BuildPath(parentDir, ".venv\Scripts\pythonw.exe")
End If

If Not fso.FileExists(pythonw) Then
    MsgBox "The Clipi source Python environment was not found." & vbCrLf & _
           "For normal use, install Clipi with installer\installer.exe. This launcher is for source developers.", _
           vbExclamation, "Clipi Source Launcher"
    WScript.Quit 1
End If

If Not fso.FileExists(scriptPath) Then
    MsgBox "Clipi main.py was not found in the project folder:" & vbCrLf & appDir, vbCritical, "Clipi Launch Error"
    WScript.Quit 1
End If

commandLine = Chr(34) & pythonw & Chr(34) & " " & Chr(34) & scriptPath & Chr(34)
shell.Run commandLine, 0, False
