$ErrorActionPreference = 'Stop'

$projectRoot = $PSScriptRoot
$defaultEsHome = Join-Path $HOME 'Downloads\elasticsearch-9.5.5-windows-x86_64\elasticsearch-9.5.5'
$defaultLsHome = Join-Path $HOME 'logstash-9.5.4'
$defaultKibanaHome = Join-Path $HOME 'Downloads\kibana-9.5.5-windows-x86_64\kibana-9.5.5'

function Get-InstallPath {
	param([string]$Name, [string]$DefaultPath)

	$value = [Environment]::GetEnvironmentVariable($Name, 'Process')
	if (-not $value) {
		$value = [Environment]::GetEnvironmentVariable($Name, 'User')
	}
	if (-not $value) {
		$value = $DefaultPath
	}
	return $value
}

$esHome = Get-InstallPath 'ES_HOME' $defaultEsHome
$lsHome = Get-InstallPath 'LS_HOME' $defaultLsHome
$kibanaHome = Get-InstallPath 'KIBANA_HOME' $defaultKibanaHome
$esBat = Join-Path $esHome 'bin\elasticsearch.bat'
$kibanaBat = Join-Path $kibanaHome 'bin\kibana.bat'
$logstashBat = Join-Path $lsHome 'bin\logstash.bat'
$esCa = Join-Path $esHome 'config\certs\http_ca.crt'
$lsCa = Join-Path $lsHome 'config\certs\http_ca.crt'
$pipeline = Join-Path $projectRoot 'logstash\armadillex.conf'
$pythonCandidates = @((Join-Path $projectRoot '.venv\Scripts\python.exe'))
$pathPython = Get-Command 'python.exe' -ErrorAction SilentlyContinue
if ($pathPython) {
	$pythonCandidates += $pathPython.Source
}

foreach ($requiredPath in @($esBat, $kibanaBat, $logstashBat, $esCa, $pipeline)) {
	if (-not (Test-Path -LiteralPath $requiredPath)) {
		throw "Required file not found: $requiredPath. Set ES_HOME, LS_HOME, or KIBANA_HOME to the correct installation folder."
	}
}

$python = $null
foreach ($candidate in $pythonCandidates | Select-Object -Unique) {
	if (-not (Test-Path -LiteralPath $candidate)) {
		continue
	}
	# Windows PowerShell turns a failed import's stderr into an error when ErrorActionPreference is Stop
	try {
		& $candidate -c 'import flask, requests' 2>$null
		$hasPackages = ($LASTEXITCODE -eq 0)
	} catch {
		$hasPackages = $false
	}
	if ($hasPackages) {
		$python = $candidate
		break
	}
}
if (-not $python) {
	throw 'No Python interpreter with Flask and Requests was found. Install the project requirements with: python -m pip install -r requirements.txt'
}

$previousEsHome = $env:ES_HOME
$previousLsHome = $env:LS_HOME
$previousEsPassword = $env:ES_PASSWORD

try {
	$env:ES_HOME = $esHome
	$env:LS_HOME = $lsHome

	$lsCertDirectory = Split-Path -Parent $lsCa
	if (-not (Test-Path -LiteralPath $lsCertDirectory)) {
		New-Item -ItemType Directory -Path $lsCertDirectory -Force | Out-Null
	}
	Copy-Item -LiteralPath $esCa -Destination $lsCa -Force

	$securePassword = Read-Host 'Enter the Elasticsearch elastic-user password' -AsSecureString
	$env:ES_PASSWORD = [System.Net.NetworkCredential]::new('', $securePassword).Password
	$securePassword.Dispose()
	if ([string]::IsNullOrWhiteSpace($env:ES_PASSWORD)) {
		throw 'The Elasticsearch password cannot be empty.'
	}

	function Test-ListeningPort {
		param([int]$Port)
		return (@(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue).Count -gt 0)
	}

	function Start-ServiceWindow {
		param([string]$Title, [string]$WorkingDirectory, [string]$Command, [switch]$WithoutEsPassword)

		$titleLiteral = $Title.Replace("'", "''")
		$directoryLiteral = $WorkingDirectory.Replace("'", "''")
		$windowScript = "`$Host.UI.RawUI.WindowTitle = '$titleLiteral'`nSet-Location -LiteralPath '$directoryLiteral'`n$Command"
		$encodedScript = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($windowScript))
		$password = $env:ES_PASSWORD
		try {
			if ($WithoutEsPassword) {
				Remove-Item Env:ES_PASSWORD -ErrorAction SilentlyContinue
			}
			Start-Process -FilePath 'powershell.exe' -WorkingDirectory $WorkingDirectory -ArgumentList @(
				'-NoExit', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $encodedScript
			) | Out-Null
		} finally {
			if ($WithoutEsPassword) {
				$env:ES_PASSWORD = $password
			}
		}
	}

	if (-not (Test-ListeningPort 9200)) {
		Start-ServiceWindow 'Elasticsearch' $esHome "& '$($esBat.Replace("'", "''"))'"
		Write-Host 'Starting Elasticsearch...'
	} else {
		Write-Host 'Elasticsearch is already listening on port 9200.'
	}

	$probeScript = @'
import os
import sys
import time
import requests

url = "https://localhost:9200"
ca = os.path.join(os.environ["ES_HOME"], "config", "certs", "http_ca.crt")
deadline = time.monotonic() + 90
last_error = "no response"

while time.monotonic() < deadline:
    try:
        response = requests.get(
            url,
            auth=("elastic", os.environ["ES_PASSWORD"]),
            verify=ca,
            timeout=3,
        )
        if response.ok:
            print("Elasticsearch is ready; certificate and password were accepted.")
            sys.exit(0)
        if response.status_code == 401:
            print("Elasticsearch rejected the password (HTTP 401).")
            sys.exit(2)
        if response.status_code < 500:
            print(f"Elasticsearch returned HTTP {response.status_code}.")
            sys.exit(2)
        last_error = f"HTTP {response.status_code}"
    except requests.exceptions.SSLError as error:
        print(f"Elasticsearch certificate validation failed: {error}")
        sys.exit(2)
    except requests.exceptions.RequestException as error:
        last_error = str(error)
    time.sleep(2)

print(f"Elasticsearch did not become ready within 90 seconds: {last_error}")
sys.exit(1)
'@

	$probeScript | & $python -
	if ($LASTEXITCODE -ne 0) {
		throw 'Elasticsearch is not ready. Check its window for startup errors, then verify the password and certificate.'
	}

	if (-not (Test-ListeningPort 9600)) {
		$logstashCommand = "& '$($logstashBat.Replace("'", "''"))' -f '$($pipeline.Replace("'", "''"))'"
		Start-ServiceWindow 'Logstash' $lsHome $logstashCommand
		Write-Host 'Starting Logstash...'
	} else {
		Write-Host 'Logstash is already listening on port 9600.'
	}

	if (-not (Test-ListeningPort 5601)) {
		Start-ServiceWindow 'Kibana' $kibanaHome "& '$($kibanaBat.Replace("'", "''"))'" -WithoutEsPassword
		Write-Host 'Starting Kibana...'
	} else {
		Write-Host 'Kibana is already listening on port 5601.'
	}

	$flaskPort = 5000
	while ((Test-ListeningPort $flaskPort) -and $flaskPort -lt 5010) {
		$flaskPort++
	}
	if (Test-ListeningPort $flaskPort) {
		throw 'Flask ports 5000 through 5010 are already in use.'
	}

	$flaskCommand = "& '$($python.Replace("'", "''"))' -m flask --app armadillex run --debug --host 127.0.0.1 --port $flaskPort"
	Start-ServiceWindow 'Armadillex Flask' $projectRoot $flaskCommand
	Write-Host "Starting Flask on port $flaskPort..."

	Start-Sleep -Seconds 3
	Start-Process 'https://localhost:9200'
	Start-Process 'http://localhost:5601'
	Start-Process "http://localhost:$flaskPort"

	Write-Host ''
	Write-Host 'Local addresses:'
	Write-Host '  Elasticsearch: https://localhost:9200'
	Write-Host '  Kibana:        http://localhost:5601'
	Write-Host "  Armadillex:    http://localhost:$flaskPort"
	Write-Host 'Keep the service windows open while using the sites.'
} finally {
	$env:ES_HOME = $previousEsHome
	$env:LS_HOME = $previousLsHome
	$env:ES_PASSWORD = $previousEsPassword
}
