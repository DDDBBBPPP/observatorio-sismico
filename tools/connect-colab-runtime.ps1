param(
    [Parameter(Mandatory = $true)]
    [string]$PublicIp,
    [ValidateRange(1, 65535)]
    [int]$LocalPort = 18889,
    [ValidateRange(1, 65535)]
    [int]$AtlasPort = 18890,
    [string]$PemPath = 'C:\Users\David\Desktop\clave\labsuser.pem'
)

$ErrorActionPreference = 'Stop'
$ssh = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh.exe'
$sshKeyscan = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh-keyscan.exe'
$sshKeygen = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh-keygen.exe'
$expectedFingerprint = 'SHA256:aUqh7w/+wCmuk1RrtOdHhpPkaPt35yqRnWp+YKChUZs'

if (-not (Test-Path -LiteralPath $PemPath)) {
    throw "No existe el PEM en $PemPath"
}

$ErrorActionPreference = 'Continue' # Windows PowerShell convierte stderr de ssh-keyscan en error.
$serverKey = @(& $sshKeyscan -T 8 -t ed25519 $PublicIp 2>$null)
$ErrorActionPreference = 'Stop'
if ($serverKey.Count -eq 0) {
    throw 'SSH no responde en la IP indicada; comprueba Learner Lab y la IP actual.'
}
$fingerprint = ($serverKey | & $sshKeygen -lf - -E sha256) -join ''
if (-not $fingerprint.Contains($expectedFingerprint)) {
    throw 'La huella ED25519 ha cambiado; conexión detenida.'
}

$knownHosts = Join-Path $env:TEMP 'observatorio-ec2-known_hosts'
$serverKey | Set-Content -LiteralPath $knownHosts -Encoding ascii
$remote = "ec2-user@$PublicIp"

if ($LocalPort -eq $AtlasPort) {
    throw 'LocalPort y AtlasPort deben ser distintos.'
}
foreach ($port in @($LocalPort, $AtlasPort)) {
    $portProbe = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $port)
    try {
        $portProbe.Start()
    } catch {
        throw "El puerto local $port está ocupado. Cierra el túnel anterior o elige otro puerto."
    } finally {
        $portProbe.Stop()
    }
}

$token = (& $ssh -i $PemPath -o IdentitiesOnly=yes -o BatchMode=yes `
    -o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$knownHosts" `
    $remote 'cat ~/.config/observatorio-analytics/jupyter-token') -join ''
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($token) -or $token.Trim().Length -lt 16 -or $token.Trim() -match '\s') {
    throw 'No se pudo leer el token privado de Jupyter en la EC2.'
}

$runtimeUrl = 'http://127.0.0.1:{0}/?token={1}' -f $LocalPort, $token.Trim()
Set-Clipboard -Value $runtimeUrl
Remove-Variable token, runtimeUrl
Write-Host "Huella verificada. URL privada copiada al portapapeles. En Colab: Conectar > Conectar a un entorno de ejecución local y pegarla."
Write-Host "Deja esta ventana abierta. JupyterLab directo: http://127.0.0.1:$LocalPort/lab/tree/observatorio.ipynb"
Write-Host "Atlas de cada consulta: http://127.0.0.1:$AtlasPort/ (enlace completo en la celda de exportación)."

$forward = '127.0.0.1:{0}:127.0.0.1:8888' -f $LocalPort
$atlasForward = '127.0.0.1:{0}:127.0.0.1:8889' -f $AtlasPort
Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'serve-colab-atlas.py') | & $ssh -L $forward -L $atlasForward -i $PemPath -o IdentitiesOnly=yes `
    -o ExitOnForwardFailure=yes -o StrictHostKeyChecking=yes `
    -o "UserKnownHostsFile=$knownHosts" $remote 'python3 -u -'
