# Allow the AirPlay engine to accept connections on Private networks.
# Needs administrator rights. The app's "Allow in firewall" button runs this.
param([Parameter(Mandatory = $true)][string]$Program)
$ErrorActionPreference = 'Stop'
$name = 'Mirror Receiver'

# Windows adds "Block" rules if its own firewall prompt was dismissed, and those
# override any Allow rule, so remove every inbound rule for this program first.
Get-NetFirewallApplicationFilter -Program $Program -ErrorAction SilentlyContinue |
    Get-NetFirewallRule | Where-Object Direction -eq 'Inbound' | Remove-NetFirewallRule
Remove-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue

New-NetFirewallRule -DisplayName $name -Direction Inbound -Program $Program `
    -Action Allow -Profile Private | Out-Null
