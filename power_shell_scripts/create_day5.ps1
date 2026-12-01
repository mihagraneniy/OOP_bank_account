
$files = @(
    "audit\__init__.py",
    "audit\audit_entry.py",
    "audit\audit_log.py",
    "audit\audit_filter.py",
    "audit\audit_report.py",
    "risk\__init__.py",
    "risk\risk_analyzer.py",
    "risk\risk_level.py",
    "risk\risk_result.py",
    "risk\risk_rules.py",
    "security\__init__.py",
    "security\security_manager.py"
)

foreach ($file in $files) {
    $directory = Split-Path $file -Parent

    New-Item -ItemType Directory -Path $directory -Force | Out-Null

    if (!(Test-Path $file)) {
        $header = "# $($file -replace '\\', '/')"
        Set-Content -Path $file -Value $header -Encoding UTF8
        Write-Host "[+] Создан: $file" -ForegroundColor Green
    }
    else {
        Write-Host "[=] Уже существует: $file" -ForegroundColor Yellow
    }
}

Write-Host "`nСтруктура Day 5 создана!" -ForegroundColor Cyan
