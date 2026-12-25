# A plain window with one text field. -Busy: its program stops answering for that many seconds, again and again.
param([string]$Title = "person", [int]$X = 20, [int]$Busy = 0, [int]$Seconds = 400)
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$f = New-Object Windows.Forms.Form
$f.Text = $Title; $f.StartPosition = "Manual"; $f.Location = "$X,40"; $f.Size = "440,300"
$n = New-Object Windows.Forms.TextBox; $n.Multiline = $true; $n.Location = "20,40"; $n.Width = 380; $n.Height = 180; $n.AccessibleName = "Notes"
$f.Controls.Add($n)
if ($Busy) { $b = New-Object Windows.Forms.Timer; $b.Interval = 500; $b.Add_Tick({ Start-Sleep -Seconds $Busy }); $b.Start() }
$t = New-Object Windows.Forms.Timer; $t.Interval = $Seconds * 1000; $t.Add_Tick({ $f.Close() }); $t.Start()
[Windows.Forms.Application]::Run($f)
