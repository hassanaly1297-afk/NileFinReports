Option Explicit
Dim shell, fs, folder, executable
Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
folder = fs.GetParentFolderName(WScript.ScriptFullName)
executable = fs.BuildPath(folder, "runtime\NileFinReports.exe")
If Not fs.FileExists(executable) Then
  MsgBox "Runtime is missing. Extract the entire ZIP before starting NileFinReports.", 16
  WScript.Quit 1
End If
shell.CurrentDirectory = folder
shell.Run Chr(34) & executable & Chr(34) & " --launcher", 0, False
