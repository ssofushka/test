param(
 [Parameter(Mandatory=$true)][string]$Source,
 [Parameter(Mandatory=$true)][string]$Destination
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $Source)) { throw "PPTX not found: $Source" }
$presentation = $null
$powerpoint = $null
try {
 $powerpoint = New-Object -ComObject PowerPoint.Application
 $powerpoint.Visible = -1
 $presentation = $powerpoint.Presentations.Open($Source, -1, 0, 0)
 # ppSaveAsPNG=18; PowerPoint exports every slide to a folder.
 $presentation.SaveAs($Destination, 18)
} finally {
 if ($null -ne $presentation) { $presentation.Close() }
 if ($null -ne $powerpoint) { $powerpoint.Quit() }
}
if (-not (Test-Path -LiteralPath $Destination)) {
 throw "PowerPoint did not produce image directory: $Destination"
}
