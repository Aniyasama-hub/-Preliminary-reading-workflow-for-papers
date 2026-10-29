param([Parameter(Mandatory=$true)][string]$Source,[Parameter(Mandatory=$true)][string]$Target)
$ErrorActionPreference='Stop'
$application=$null
$document=$null
$kind=[System.IO.Path]::GetExtension($Source).ToLowerInvariant()
try {
    if ($kind -in '.doc','.docx','.odt','.rtf','.txt') {
        $application=New-Object -ComObject Word.Application
        $application.Visible=$false
        $application.DisplayAlerts=0
        $application.AutomationSecurity=3
        $document=$application.Documents.Open($Source,$false,$true,$false)
        $document.ExportAsFixedFormat($Target,17)
    } elseif ($kind -in '.xls','.xlsx','.ods') {
        $application=New-Object -ComObject Excel.Application
        $application.Visible=$false
        $application.DisplayAlerts=$false
        $application.AutomationSecurity=3
        $application.AskToUpdateLinks=$false
        $document=$application.Workbooks.Open($Source,0,$true)
        $document.ExportAsFixedFormat(0,$Target,0,$true,$true)
    } elseif ($kind -in '.ppt','.pptx','.odp') {
        $application=New-Object -ComObject PowerPoint.Application
        $application.AutomationSecurity=3
        $document=$application.Presentations.Open($Source,$true,$false,$false)
        $document.SaveAs($Target,32)
    } else {throw 'Unsupported Office input format'}
    if (-not [System.IO.File]::Exists($Target)) {throw 'Office did not create a PDF'}
} finally {
    if ($null -ne $document) {
        if ($kind -in '.doc','.docx','.odt','.rtf','.txt') {$document.Close(0)}
        elseif ($kind -in '.xls','.xlsx','.ods') {$document.Close($false)}
        else {$document.Close()}
        [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($document)
    }
    if ($null -ne $application) {$application.Quit();[void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($application)}
}
