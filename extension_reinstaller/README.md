# Browser Extension Reinstaller

一个 Windows 桌面小工具：点击按钮后，关闭 Chrome/Edge，清理指定扩展的旧安装记录，然后用浏览器策略重新安装扩展。

## 适合的场景

- 你有一个 Chrome Web Store 或 Microsoft Edge Add-ons 里的扩展 ID。
- 你希望每次点击工具后自动卸载旧版本，再让浏览器重新安装。
- 你要测试自己的扩展更新流程，或修复扩展损坏、安装异常。

## 不适合的场景

- 绕过 DRM、平台限制、付费内容或网站保护。
- 强制卸载公司/学校托管的扩展。
- 在浏览器正在运行时直接改 profile 文件。工具会默认关闭浏览器。

## 使用方法

### 图形界面

1. 双击 `run.bat`，或桌面上的 `浏览器扩展重装器` 快捷方式。
2. 选择浏览器：Chrome 或 Edge。
3. 填入扩展 ID。
4. 选择安装来源：
   - Chrome Web Store
   - Microsoft Edge Add-ons
   - Unpacked local folder，本地未打包扩展目录
5. 点击 `重新安装扩展`。

### Video DownloadHelper 一键重装

双击 `reinstall_video_downloadhelper.bat`，或桌面上的 `重装 Video DownloadHelper` 快捷方式。

它会默认执行：

- 浏览器：Chrome
- Profile：Default
- 扩展：Video DownloadHelper
- 来源：Chrome Web Store
- 先关闭 Chrome
- 移除旧的安装策略或外部扩展注册表入口
- 删除扩展主体和常见扩展数据目录，并保存备份
- 重新写入安装入口
- 重新打开 Chrome，并等待扩展目录重新下载出现

工具会在 `extension_reinstaller/backups` 下保存被修改的浏览器配置备份。

## 常见扩展 ID

Video DownloadHelper 的 Chrome 扩展 ID 通常是：

```text
lmjnegcaeklhafolokijcfjliaokphfk
```

不同浏览器商店或版本可能不同，请以扩展详情页 URL 里的 ID 为准。

## 注意

- Chrome/Edge 可能需要重启一次才会应用策略安装。
- 如果写入浏览器策略时出现“拒绝访问”，工具会自动改用用户级外部扩展注册表安装方式。
- 如果浏览器提示“由组织管理”，这是因为工具使用了用户级浏览器策略来安装扩展。点击“移除安装策略”可以清掉本工具写入的策略。
- 对本地未打包扩展，工具会用 `--load-extension` 启动浏览器；这更适合开发调试，不等同于商店扩展的永久安装。
