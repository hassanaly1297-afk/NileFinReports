Option Explicit
Dim shell, fs, directory, executable
Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
directory = fs.GetParentFolderName(WScript.ScriptFullName)
executable = fs.BuildPath(directory, "NileFinReports.exe")
If Not fs.FileExists(executable) Then
  MsgBox "NileFinReports.exe is missing. Extract the complete portable folder.", 16
  WScript.Quit 1
End If
shell.CurrentDirectory = directory
shell.Run Chr(34) & executable & Chr(34) & " --launcher", 0, False
