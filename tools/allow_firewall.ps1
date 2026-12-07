# Allow the AirPlay engine to accept connections on Private networks.
# Needs administrator rights. The app's "Allow in firewall" button runs this.
param([Parameter(Mandatory = $true)][string]$Program)
$ErrorActionPreference = 'Stop'

# Windows adds "Block" rules if its own firewall prompt was dismissed, and those
# override any Allow rule. Remove inbound Block rules for this program and any
# previous Mirror Receiver rule, while keeping user-managed Allow rules intact.
Get-NetFirewallApplicationFilter -Program $Program -ErrorAction SilentlyContinue |
    Get-NetFirewallRule |
    Where-Object { $_.Direction -eq 'Inbound' -and ($_.Action -eq 'Block' -or $_.DisplayName -eq 'Mirror Receiver') } |
    Remove-NetFirewallRule

New-NetFirewallRule -DisplayName 'Mirror Receiver' -Direction Inbound -Program $Program `
    -Action Allow -Profile Private | Out-Null
