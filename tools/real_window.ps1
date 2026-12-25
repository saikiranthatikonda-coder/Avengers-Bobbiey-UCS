# A small window for tools/real_checks.py control: ordinary Windows fields and buttons, nothing behind them. -Letter: only one large text field,
# the window in which the simulated person works. -Question "…": a real message box with Yes and No (-Fine: only OK); its answer is the exit code. PowerShell doesn't tell $notes from $Notes: a parameter must never have a variable's name.
param([int]$Seconds = 300, [string]$Title = "BUCS test window", [int]$X = 60, [int]$Y = 60, [switch]$Letter, [string]$Question = "", [switch]$Fine, [int]$Wait = 0)
$ErrorActionPreference = "Stop"                              # a window with a field missing would look like a fault of BUCS
Start-Sleep -Seconds $Wait                                   # -Wait: a program that takes its time
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
if ($Question) {
  if ($Fine) { exit [int][Windows.Forms.MessageBox]::Show($Question, $Title, "OK", "Information") }
  exit [int][Windows.Forms.MessageBox]::Show($Question, $Title, "YesNo", "Warning")
}
$f = New-Object Windows.Forms.Form
$f.Text = $Title; $f.StartPosition = "Manual"; $f.Location = "$X,$Y"; $f.Size = "640,520"
if ($Letter) {
  $f.Size = "440,300"
  $n = New-Object Windows.Forms.TextBox; $n.Multiline = $true; $n.Location = "20,40"; $n.Width = 380; $n.Height = 180; $n.AccessibleName = "Notes"
  $f.Controls.Add($n)
  $t = New-Object Windows.Forms.Timer; $t.Interval = $Seconds * 1000; $t.Add_Tick({ $f.Close() }); $t.Start()
  [Windows.Forms.Application]::Run($f)
  exit
}
$script:y = 20
function Row($label, $ctl) {
  $l = New-Object Windows.Forms.Label; $l.Text = $label; $l.Location = "20,$script:y"; $l.Width = 120
  $ctl.Location = "150,$script:y"; $ctl.AccessibleName = $label
  $f.Controls.Add($l); $f.Controls.Add($ctl); $script:y += 36
}
$first = New-Object Windows.Forms.TextBox; $first.Width = 300; Row "First name" $first
$last = New-Object Windows.Forms.TextBox; $last.Width = 300; Row "Last name" $last
$pw = New-Object Windows.Forms.TextBox; $pw.UseSystemPasswordChar = $true; $pw.Width = 300; Row "Password" $pw
$office = New-Object Windows.Forms.ComboBox; $office.DropDownStyle = "DropDownList"
[void]$office.Items.AddRange(@("Pune", "Bengaluru", "Chennai", "Delhi")); $office.SelectedIndex = 0; Row "Office" $office
$news = New-Object Windows.Forms.CheckBox; $news.Text = "Newsletter"; Row "Newsletter" $news
$notes = New-Object Windows.Forms.TextBox; $notes.Multiline = $true; $notes.Width = 420; $notes.Height = 80; Row "Notes" $notes
$script:y += 60
$save = New-Object Windows.Forms.Button; $save.Text = "Save"; $save.Location = "150,$script:y"; $f.Controls.Add($save)
$state = New-Object Windows.Forms.Label; $state.Text = "not saved"; $state.Width = 330; $state.Location = "250,$script:y"; $f.Controls.Add($state)
$save.Add_Click({ $state.Text = "saved $($first.Text) $($last.Text), $($office.Text), newsletter $(if ($news.Checked) { 'yes' } else { 'no' })" })
$t = New-Object Windows.Forms.Timer; $t.Interval = $Seconds * 1000; $t.Add_Tick({ $f.Close() }); $t.Start()
[Windows.Forms.Application]::Run($f)
