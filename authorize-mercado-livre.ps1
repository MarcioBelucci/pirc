$ErrorActionPreference = 'Stop'

function ConvertTo-Base64Url($Bytes) {
    [Convert]::ToBase64String($Bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

$appId = (Read-Host 'App ID numerico no DevCenter').Trim()
if ($appId -notmatch '^\d+$') { throw 'Informe somente os numeros do App ID.' }
$redirect = (Read-Host 'Redirect URI exatamente como consta no DevCenter').Trim()
$registered = [uri]$redirect
if (!$registered.IsAbsoluteUri -or $registered.Scheme -ne 'https' -or $registered.Host -ne 'pirc.ventry.com.br' -or $registered.Query -or $registered.Fragment) {
    throw 'Informe a Redirect URI HTTPS salva em pirc.ventry.com.br.'
}

$state = [guid]::NewGuid().ToString('N')
$bytes = New-Object byte[] 32
$random = [Security.Cryptography.RandomNumberGenerator]::Create()
$random.GetBytes($bytes)
$random.Dispose()
$verifier = ConvertTo-Base64Url $bytes
$sha = [Security.Cryptography.SHA256]::Create()
$challenge = ConvertTo-Base64Url ($sha.ComputeHash([Text.Encoding]::ASCII.GetBytes($verifier)))
$sha.Dispose()
$encoded = [uri]::EscapeDataString($redirect)
Start-Process "https://auth.mercadolivre.com.br/authorization?response_type=code&client_id=$appId&redirect_uri=$encoded&state=$state&code_challenge=$challenge&code_challenge_method=S256"

$secureCallback = Read-Host 'Autorize no navegador e cole a URL completa de retorno aqui' -AsSecureString
$callback = [uri]([pscredential]::new('callback', $secureCallback).GetNetworkCredential().Password.Trim())
if (!$callback.IsAbsoluteUri -or $callback.GetLeftPart([UriPartial]::Path) -cne $registered.GetLeftPart([UriPartial]::Path)) {
    throw 'A URL de retorno difere da Redirect URI cadastrada.'
}
$query = @{}
foreach ($pair in ($callback.Query.TrimStart('?') -split '&')) {
    $key, $value = $pair -split '=', 2
    if ($key -and $null -ne $value) { $query[$key] = [uri]::UnescapeDataString($value) }
}
if ($query.state -cne $state -or !$query.code) {
    throw 'O retorno nao contem codigo e state validos para esta tentativa.'
}

$secret = Read-Host 'Client Secret da mesma aplicacao' -AsSecureString
try {
    $result = Invoke-RestMethod -Method Post -Uri 'https://api.mercadolibre.com/oauth/token' -ContentType 'application/x-www-form-urlencoded' -Body @{
        grant_type = 'authorization_code'
        client_id = $appId
        client_secret = [pscredential]::new('meli', $secret).GetNetworkCredential().Password.Trim()
        code = $query.code
        redirect_uri = $redirect
        code_verifier = $verifier
    }
} catch {
    if ($_.ErrorDetails.Message -match 'invalid_client') {
        throw 'Mercado Livre: invalid_client. O App ID ou o Client Secret enviado foi rejeitado.'
    }
    if ($_.ErrorDetails.Message -match 'invalid_grant') { throw 'Mercado Livre: invalid_grant. Gere uma nova autorizacao.' }
    throw 'A troca do codigo pelo token falhou.'
}
if (!$result.access_token) { throw 'A resposta nao trouxe um token de acesso.' }
$env:MERCADO_LIVRE_ACCESS_TOKEN = $result.access_token
Write-Host 'Token configurado nesta janela.'
