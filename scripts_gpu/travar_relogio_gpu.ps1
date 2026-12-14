# Trava o relógio da RTX 5060 Ti em no máximo 2400 MHz (de 3090) para cortar os picos de energia
# que derrubaram a placa em 13/12/2026 ("GPU is lost" com o qwen3:14b a ~95%).
# Também cria a tarefa "Pandora - trava relogio GPU", que reaplica a trava a cada inicialização
# (a trava do nvidia-smi se perde ao reiniciar).
#
# Rode no PowerShell COMO ADMINISTRADOR:
#   powershell -ExecutionPolicy Bypass -File "C:\Users\rcmin\Projetos\S-ndrome-Pandora\scripts_gpu\travar_relogio_gpu.ps1"
# Para desfazer (volta ao relógio normal e apaga a tarefa):
#   powershell -ExecutionPolicy Bypass -File "C:\Users\rcmin\Projetos\S-ndrome-Pandora\scripts_gpu\travar_relogio_gpu.ps1" -Desfazer
param([switch]$Desfazer)

$MIN_MHZ = 180
$MAX_MHZ = 2400
$TAREFA = 'Pandora - trava relogio GPU'
$smi = (Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue).Source
if (-not $smi) { $smi = 'C:\Windows\System32\nvidia-smi.exe' }

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Write-Host 'Abra o PowerShell como administrador (botão direito > Executar como administrador) e rode de novo.' -ForegroundColor Red
    exit 1
}

if ($Desfazer) {
    & $smi -rgc
    Unregister-ScheduledTask -TaskName $TAREFA -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host 'Relógio da placa de volta ao normal; tarefa de inicialização removida.' -ForegroundColor Green
    exit 0
}

& $smi -lgc "$MIN_MHZ,$MAX_MHZ"
if ($LASTEXITCODE -ne 0) {
    Write-Host 'O nvidia-smi recusou a trava; nada foi alterado.' -ForegroundColor Red
    exit 1
}

$acao = New-ScheduledTaskAction -Execute $smi -Argument "-lgc $MIN_MHZ,$MAX_MHZ"
$gatilho = New-ScheduledTaskTrigger -AtStartup
$quem = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$conf = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName $TAREFA -Description "Trava o relógio da RTX em $MIN_MHZ-$MAX_MHZ MHz a cada inicialização (picos de energia derrubavam a placa)." `
    -Action $acao -Trigger $gatilho -Principal $quem -Settings $conf -Force | Out-Null

Write-Host ''
Write-Host "Pronto: relógio da placa travado em no máximo $MAX_MHZ MHz, e reaplicado a cada inicialização." -ForegroundColor Green
Write-Host 'Para desfazer: rode este script com -Desfazer.'
