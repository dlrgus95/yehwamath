# 아산페이 주유소 데이터 받기 (Windows PowerShell 5.1 이상)
# 한국조폐공사 서버가 해외(GitHub) IP를 막기 때문에, 한국에 있는 PC에서 실행합니다.
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Api      = 'https://apis.data.go.kr/B190001/localFranchisesV3/franchiseV3'
$Region   = '44200'   # 충청남도 아산시
$PerPage  = 1000
$GasName  = '주유소|충전소|오일뱅크|에너지|SK네트웍스|GS칼텍스|S-?OIL|에쓰오일|알뜰'
$Policy   = '정\s*책\s*수\s*당\s*전\s*용'
$OutDir   = Join-Path (Split-Path -Parent $PSScriptRoot) 'data'

Write-Host ''
Write-Host '공공데이터포털 [일반 인증키(Decoding)]를 붙여넣고 Enter를 누르세요.'
Write-Host '(마우스 오른쪽 클릭 = 붙여넣기)'
$key = (Read-Host '인증키').Trim()
if (-not $key) { throw '인증키가 비어 있습니다.' }
if ($key.Contains('%')) { $key = [uri]::UnescapeDataString($key) }
$encKey = [uri]::EscapeDataString($key)

function Get-Page([int]$page) {
    $url = "$Api" + "?serviceKey=$encKey&page=$page&perPage=$PerPage&returnType=JSON&cond%5Busage_rgn_cd%3A%3AEQ%5D=$Region"
    for ($i = 1; $i -le 4; $i++) {
        try {
            $raw = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 60
            $text = [Text.Encoding]::UTF8.GetString($raw.RawContentStream.ToArray())
            return ($text | ConvertFrom-Json)
        } catch {
            $msg = $_.Exception.Message
            if ($text) { $msg = $text.Substring(0, [Math]::Min(300, $text.Length)) }
            Write-Host "  $page 페이지 응답 오류 (시도 $i/4): $msg" -ForegroundColor Yellow
            Start-Sleep -Seconds ([Math]::Pow(2, $i))
            $text = $null
        }
    }
    throw '공공데이터포털에서 데이터를 받지 못했습니다. 위 오류 메시지를 알려 주세요.'
}

$rows = New-Object System.Collections.ArrayList
$page = 1
while ($true) {
    $res = Get-Page $page
    $data = @($res.data)
    $total = [int]$res.matchCount
    if (-not $total) { $total = [int]$res.totalCount }
    foreach ($d in $data) { if ($d) { [void]$rows.Add($d) } }
    Write-Host ("  {0}페이지: {1}건 (누적 {2}/{3})" -f $page, $data.Count, $rows.Count, $total)
    if ($data.Count -eq 0 -or $rows.Count -ge $total) { break }
    $page++
}

function Test-Gas($r) {
    $ksic = [string]$r.ksic_cd
    if ($ksic.StartsWith('47711') -or $ksic.StartsWith('47712')) { return $true }
    $name = "$($r.frcs_nm) $($r.qr_reg_conm)"
    return ($name -match $GasName) -and (($name -match '주유|충전') -or $ksic.StartsWith('477'))
}
function Test-Policy($r) {
    foreach ($p in $r.PSObject.Properties) {
        if ($p.Value -is [string] -and $p.Value -match $Policy) { return $true }
    }
    return $false
}
function To-Num($v) {
    $n = 0.0
    if ([double]::TryParse([string]$v, [ref]$n) -and $n -ne 0) { return $n }
    return $null
}

$gas = @($rows | Where-Object { (Test-Gas $_) -and ([string]$_.bzmn_stts -ne '03') -and ([string]$_.frcs_reg_se -ne '03') })
$kept = New-Object System.Collections.ArrayList
$excluded = New-Object System.Collections.ArrayList
$seen = @{}; $seenEx = @{}
foreach ($r in $gas) {
    $k = "$($r.brno)|$($r.frcs_addr)"
    if (Test-Policy $r) {
        if (-not $seenEx.ContainsKey($k)) { $seenEx[$k] = 1; [void]$excluded.Add([pscustomobject]@{ name = $r.frcs_nm; addr = $r.frcs_addr }) }
        continue
    }
    if ($seen.ContainsKey($k)) { continue }
    $seen[$k] = 1
    $addr = (@($r.frcs_addr, $r.frcs_dtl_addr) | Where-Object { $_ }) -join ' '
    $ksicName = $r.ksic_cd_nm; if (-not $ksicName) { $ksicName = $r.ksic_cd }
    [void]$kept.Add([ordered]@{
        name = ([string]$r.frcs_nm).Trim()
        addr = $addr.Trim()
        tel  = [string]$r.frcs_rprs_telno
        ksic = [string]$ksicName
        emd  = [string]$r.emd_nm
        lat  = (To-Num $r.lat)
        lng  = (To-Num $r.lot)
    })
}
$sorted = @($kept | Sort-Object { $_.emd }, { $_.name })

$out = [ordered]@{
    meta = [ordered]@{
        source = '한국조폐공사_통합_가맹점기본정보 (data.go.kr 15119539)'
        region = '충청남도 아산시'
        fetched_at = (Get-Date -Format 'yyyy-MM-dd HH:mm')
        count = $sorted.Count
        excluded_policy_only = $excluded.Count
    }
    stations = $sorted
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$utf8 = New-Object System.Text.UTF8Encoding($false)
$jsonPath = Join-Path $OutDir 'gas_stations.json'
[IO.File]::WriteAllText($jsonPath, ($out | ConvertTo-Json -Depth 5), $utf8)
$excluded | Export-Csv -Path (Join-Path $OutDir 'excluded_policy_only.csv') -NoTypeInformation -Encoding UTF8

Write-Host ''
Write-Host ("아산시 가맹점 {0}건 -> 주유소/충전소 {1}건 -> 지도 표시 {2}곳 (정책수당 전용 제외 {3}곳)" -f $rows.Count, $gas.Count, $sorted.Count, $excluded.Count) -ForegroundColor Green
Write-Host "만들어진 파일: $jsonPath" -ForegroundColor Green
Write-Host '이 파일을 GitHub 저장소의 data 폴더에 올리면 지도에 표시됩니다.'
