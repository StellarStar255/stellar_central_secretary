# 知识秘书 Android 试用版

支持 Android 8.0 及以上，当前界面为简体中文。电脑运行知识秘书并开启「设置 → 手机连接」。在安卓端扫码，或选取配对码图片，核对两端的六位数后在电脑上批准。二维码含一次性密钥，应避免转发或同步到共享相册。

- **连接**　可保存和切换多台电脑。凭据由 Android Keystore 中的密钥加密保存。移除本机配对不会撤销电脑授权。需要永久撤销时，请在电脑上移除手机。
- **外出前**　两端加入同一 Tailscale 网络，允许手机访问电脑的手机连接端口。先在本地连通一次，让手机保存远程地址。电脑保持唤醒，手机切到移动数据后查看顶部连接方式。客户端并行验证已保存的 HTTPS 地址，按证书指纹确认电脑身份。Tailscale 标记按地址段判断，无法区分 Tailscale 内部的直连与中继。地址及端口都失效时，重新扫描电脑二维码。
- **归档**　输入文字或网址，可从系统分享菜单接收资料。图片、文件每次最多 8 个，合计 10 MB。发送前确认当前电脑。离线提交后保存在应用私有目录，打开应用时自动重试。切换电脑不会将原队列发到另一台电脑。卸载或清除应用数据会删除未发送内容。
- **知识库**　查询前 50 条匹配资料，阅读正文与摘要，修改标题和标签，保存原始附件。
- **对话**　先在「连接 → 隐私与 AI」核对电脑使用的模型服务并决定是否授权。可新建或继续共享对话，显示最近 20 条消息、回答进度和引用。自动摘要单独授权。
- 目前未提供 iPhone 的附近 Wi-Fi 与蓝牙中继、Bonjour 发现、历史离线阅读和应用内拍照。可以从系统相机或相册分享照片。

## 本机构建

使用 JDK 17、Android SDK Platform 35、Build Tools 35.0.1，设置 `JAVA_HOME`、`ANDROID_HOME` 并将 JDK 的 bin 加入 PATH。从仓库根目录执行以下命令。脚本校验依赖 SHA-256，使用本地调试密钥签名，不用于正式发布。

```sh
bash android/build.sh
adb install -r android/build/Stellar-Secretary-Android.apk
```

扫码、凭据存储与构建脚本改编自 [Stellar Smart Terminal](https://github.com/StellarStar255/stellar_smart_terminal) 的 Android 项目，见 [MIT 许可](LICENSE-Smart-Terminal)。

## 验证

指定测试模拟器的 ANDROID_SERIAL，使用独立测试包验证地址限制、Tailscale IPv4/IPv6、凭据保存和队列隔离。

```sh
bash android/build.sh --test
adb install -r android/build/Checks.apk
adb shell am instrument -w io.github.stellarstar255.secretary.android.checks/io.github.stellarstar255.secretary.android.Checks
```

端到端测试使用安装了项目依赖的 Python 环境。下列服务只监听本机回环地址，使用临时知识库和模拟模型回复。不要提交测试目录。

```sh
D=$(mktemp -d)
.venv/bin/python scripts/check_android_peer.py "$D" &
echo "$D"
```

等待生成 port 文件。启用 Android 15 模拟器时添加 `-camera-back "imagefile:$D/camera.png"`，或把 invite.png 传到测试模拟器后在应用内选择。执行以下命令建立测试通道。

```sh
port=$(cat "$D/port")
adb reverse tcp:$port tcp:$port
```

扫码后对照应用和 `$D/digits`，一致时执行 `touch "$D/approve"`。归档虚构资料、检索和修改标签、回读附件，并在授权后检查对话的模拟回复。移除再恢复 adb reverse 可检查离线重试。counts 文件依次记录配对、资料和会话数量。结束时执行以下命令。

```sh
adb reverse --remove tcp:$port
touch "$D/stop"
```
