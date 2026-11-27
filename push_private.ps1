# 把 studio-core 推到 GitHub 私有仓库。双击同目录的 推到私有仓库.bat 运行。
# 只建私有仓库；如果同名仓库已经存在但是公开的，直接停下，不推。
$ErrorActionPreference = 'Stop'
$Name = 'studio-core'
Set-Location -LiteralPath $PSScriptRoot
function Fail($msg) { Write-Host ''; Write-Host "没推成：$msg" -ForegroundColor Red; exit 1 }

if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Fail '这台电脑没有 git' }

# 1. 本地仓库
if (-not (Test-Path '.git')) {
  git init -q -b main
  if ($LASTEXITCODE) { Fail 'git init 失败' }
}
git add -A
$changes = git status --porcelain
if ($changes) {
  git commit -q -m "studio 0.3.0：总包框架、文件格式、环境检查、标识码工具"
  if ($LASTEXITCODE) { Fail 'git commit 失败（没设 git 的 user.name / user.email 的话先设一下）' }
}

# 2. 拿 GitHub 登录凭据：先用 gh，没有就用 git 存过的
$token = $null
if (Get-Command gh -ErrorAction SilentlyContinue) {
  $t = (gh auth token 2>$null)
  if ($LASTEXITCODE -eq 0 -and $t) { $token = $t.Trim() }
}
if (-not $token) {
  $out = "protocol=https`nhost=github.com`n`n" | git credential fill 2>$null
  foreach ($line in $out) { if ($line -like 'password=*') { $token = $line.Substring(9) } }
}
if (-not $token) { Fail '找不到 GitHub 登录凭据：先用 git 往 GitHub 推过一次，或者装 gh 并 gh auth login' }
$H = @{ Authorization = "token $token"; 'User-Agent' = 'studio-push'; Accept = 'application/vnd.github+json' }

# 3. 确认账号
try { $me = Invoke-RestMethod -Headers $H -Uri 'https://api.github.com/user' } catch { Fail "GitHub 凭据不能用：$($_.Exception.Message)" }
$Owner = $me.login
Write-Host "GitHub 账号：$Owner"

# 4. 建私有仓库（已经有就检查是不是私有）
$repo = $null
try { $repo = Invoke-RestMethod -Headers $H -Uri "https://api.github.com/repos/$Owner/$Name" } catch { $repo = $null }
if ($repo) {
  if (-not $repo.private) { Fail "$Owner/$Name 已经存在，而且是公开的。为了不公开，没推。" }
  Write-Host "私有仓库已存在：$Owner/$Name"
} else {
  $body = @{ name = $Name; private = $true; description = 'studio 做视频总包（私有）' } | ConvertTo-Json
  try { $repo = Invoke-RestMethod -Method Post -Headers $H -Uri 'https://api.github.com/user/repos' -Body $body -ContentType 'application/json; charset=utf-8' }
  catch { Fail "建仓库失败：$($_.Exception.Message)" }
  if (-not $repo.private) { Fail '建出来的仓库不是私有的，没推，去网页上检查一下' }
  Write-Host "建好了私有仓库：$Owner/$Name"
}

# 5. 推
$url = "https://github.com/$Owner/$Name.git"
$cur = (git remote get-url origin 2>$null)
if ($LASTEXITCODE) { git remote add origin $url } elseif ($cur -ne $url) { git remote set-url origin $url }
git push -u origin main
if ($LASTEXITCODE) { Fail 'git push 失败，看上面的报错' }

# 6. 再确认一次是私有
$repo = Invoke-RestMethod -Headers $H -Uri "https://api.github.com/repos/$Owner/$Name"
Write-Host ''
Write-Host "推好了：https://github.com/$Owner/$Name （private = $($repo.private)）" -ForegroundColor Green
