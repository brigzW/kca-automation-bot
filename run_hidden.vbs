Set WshShell = CreateObject("WScript.Shell")

' Wait 10 minutes (600,000 milliseconds) on startup
WScript.Sleep 600000 

Do
    ' Run the bot script and wait for it to finish (the True parameter)
    WshShell.Run chr(34) & "C:\Users\ADMIN\kca-auto-drafter\start_bot_delayed.bat" & Chr(34), 0, True
    
    ' Wait 6 hours (21,600,000 milliseconds) before running again
    WScript.Sleep 21600000
Loop
