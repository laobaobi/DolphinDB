param(
    [Parameter(Mandatory=$true)][string]$InputDocx,
    [Parameter(Mandatory=$true)][string]$OutputPdf,
    [switch]$CompactContents
)

$ErrorActionPreference = 'Stop'
$thesisWord = New-Object -ComObject Word.Application
$thesisWord.Visible = $false
$thesisWord.DisplayAlerts = 0
$thesisDoc = $null
try {
    $thesisDoc = $thesisWord.Documents.Open($InputDocx, $false, $false, $false)
    $thesisDoc.Repaginate()
    for ($i=1; $i -le $thesisDoc.TablesOfContents.Count; $i++) {
        $thesisDoc.TablesOfContents.Item($i).Update()
        if ($CompactContents) {
            $tocRange = $thesisDoc.TablesOfContents.Item($i).Range
            $tocRange.ParagraphFormat.LineSpacingRule = 0
            $tocRange.ParagraphFormat.SpaceBefore = 0
            $tocRange.ParagraphFormat.SpaceAfter = 2
            $tocRange.Font.Size = 10.5
        }
    }
    $thesisDoc.Repaginate()
    for ($i=1; $i -le $thesisDoc.TablesOfContents.Count; $i++) {
        $thesisDoc.TablesOfContents.Item($i).UpdatePageNumbers()
    }
    $thesisDoc.Save()
    $thesisDoc.ExportAsFixedFormat($OutputPdf, 17)
    Write-Output ("Word 已导出 {0} 页" -f $thesisDoc.ComputeStatistics(2))
} finally {
    if ($null -ne $thesisDoc) { $thesisDoc.Close(0) }
    $thesisWord.Quit()
}
