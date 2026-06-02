# mitmproxy CA 证书安装指南

> ⚠️ **重要**：安装 CA 证书后才能解密 HTTPS 流量

## Windows 证书安装

### 方法一：自动安装（推荐）

1. 启动 mitmdump（会自动生成证书）

```batch
mitmdump
```

2. 打开 Windows 证书管理器

```powershell
# 方式1：运行对话框
certmgr.msc

# 方式2：PowerShell
Start-Process certmgr.msc
```

3. 导入证书

   - 右键点击 **"受信任的根证书颁发机构"** → **"所有任务"** → **"导入"**
   - 选择证书文件：
     ```
     %USERPROFILE%\.mitmproxy\mitmproxy-ca-cert.cer
     ```
   - 选择 **"将所有的证书放入下列存储"**
   - 浏览选择 **"受信任的根证书颁发机构"**
   - 确认安全警告，点击 **"是"**

### 方法二：PowerShell 自动化

```powershell
# 以管理员权限运行
$cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2
$cert.Import("$env:USERPROFILE\.mitmproxy\mitmproxy-ca-cert.cer")

$store = New-Object System.Security.Cryptography.X509Certificates.X509Store("Root", "LocalMachine")
$store.Open("ReadWrite")
$store.Add($cert)
$store.Close()

Write-Host "证书安装成功！"
```

### 方法三：Chrome/Firefox 应用证书

某些应用使用自己的证书存储，需要单独配置：

**Chrome**：
1. 访问 `chrome://settings/certificates`
2. 点击 **"管理证书"** → **"受信任的根证书颁发机构"**
3. 导入同上

**Electron 应用（如 Windsurf）**：
Electron 使用系统证书，但可能需要额外配置。

---

## macOS 证书安装

### 方法一：UI 操作

1. 启动 mitmdump 生成证书

```bash
mitmdump
```

2. 打开 Keychain Access

```bash
open -a "Keychain Access"
```

3. 导入证书

   - 文件 → 导入项目
   - 选择 `~/.mitmproxy/mitmproxy-ca-cert.pem`
   - 选择登录或系统钥匙串
   - 勾选 **"信任使用此证书的网站"**

4. 双击证书，展开 **"信任"** 部分
   - 选择 **"始终信任"**

### 方法二：命令行

```bash
# 导入到系统钥匙串
sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain ~/.mitmproxy/mitmproxy-ca-cert.pem

# 或导入到登录钥匙串
security add-trusted-cert -d -r trustRoot -k ~/Library/Keychains/login.keychain ~/.mitmproxy/mitmproxy-ca-cert.pem
```

---

## Linux 证书安装

### Ubuntu/Debian

```bash
# 复制证书
sudo cp ~/.mitmproxy/mitmproxy-ca-cert.pem /usr/local/share/ca-certificates/mitmproxy.crt

# 更新证书存储
sudo update-ca-certificates
```

### Fedora/RHEL

```bash
# 复制证书
sudo cp ~/.mitmproxy/mitmproxy-ca-cert.pem /etc/pki/ca-trust/source/anchors/mitmproxy.crt

# 更新证书存储
sudo update-ca-trust extract
```

### Arch Linux

```bash
# 复制证书到系统目录
sudo cp ~/.mitmproxy/mitmproxy-ca-cert.pem /etc/ca-certificates/trust-source/anchors/mitmproxy.pem

# 更新证书存储
sudo trust extract-compat
```

---

## 验证证书安装

### 方法一：浏览器验证

1. 启动 mitmdump
2. 访问 http://mitm.it
3. 如果看到欢迎页面，说明证书已生效

### 方法二：命令行验证

```bash
# 检查证书是否存在
ls -la ~/.mitmproxy/

# 测试代理连接
curl --proxy http://127.0.0.1:8080 https://server.codeium.com -v
```

---

## 常见问题

### Q: Windsurf 仍然无法连接？

A: Windsurf 基于 Electron，可能需要：

1. 设置环境变量：
```bash
set ELECTRON_TRUSTED_HOST_PAIRS=127.0.0.1
```

2. 或使用命令行参数启动 Windsurf：
```powershell
# Windows
"C:\Path\To\Windsurf.exe" --ignore-certificate-errors

# macOS
open -a Windsurf --args --ignore-certificate-errors
```

### Q: 只想捕获特定域名？

A: 使用 mitmproxy 过滤表达式：

```bash
# 只捕获 server.codeium.com
mitmdump -w capture.flow "server.codeium.com"

# 排除遥测流量
mitmdump -w capture.flow "~d server.codeium.com & ~u /^(?!.*telemetry).*$/"
```

### Q: 抓包文件太大？

A: 使用流量限制：

```bash
# 最多捕获 100MB
mitmdump -w capture.flow --set flow_size_limit=100
```

---

## 清理

抓包完成后，建议：
1. 从系统证书存储中移除 mitmproxy 证书
2. 关闭系统代理
3. 删除临时抓包文件
