# 知识秘书 Android 试用版

支持 Android 8.0 及以上，当前界面为简体中文。电脑运行知识秘书并开启「设置 → 手机连接」。在安卓端扫码，或选取配对码图片，核对两端的六位数后在电脑上批准。二维码含一次性密钥，应避免转发或同步到共享相册。

- **界面主题**　点任意主页面右上角的「主题」，预览并切换青竹、暖纸、晴空、深海、石墨或墨黑。默认沿用青竹。「跟随系统」在浅色模式使用青竹，深色模式使用深海。选择保存在手机上，所有已配对电脑共用。
- **连接**　可保存和切换多台电脑。凭据由 Android Keystore 中的密钥加密保存。移除本机配对不会撤销电脑授权。需要永久撤销时，请在电脑上移除手机。
- **外出前**　两端加入同一 Tailscale 网络，允许手机访问电脑的手机连接端口。先在本地连通一次，让手机保存远程地址。电脑保持唤醒，手机切到移动数据后查看顶部连接方式。客户端并行验证已保存的 HTTPS 地址，按证书指纹确认电脑身份。Tailscale 标记按地址段判断，无法区分 Tailscale 内部的直连与中继。地址及端口都失效时，重新扫描电脑二维码。
- **归档**　输入文字或网址，可从系统分享菜单接收资料。图片、文件每次最多 8 个，合计 10 MB。发送前确认当前电脑。离线提交后保存在应用私有目录，打开应用时自动重试。切换电脑不会将原队列发到另一台电脑。卸载或清除应用数据会删除未发送内容。
- **知识库**　查询前 50 条匹配资料，阅读正文与摘要，修改标题和标签，保存原始附件。
- **对话**　先在「连接 → 隐私与 AI」核对电脑使用的模型服务并决定是否授权。可新建或继续共享对话，显示最近 20 条消息、回答进度和引用。自动摘要单独授权。
- 目前未提供 iPhone 的附近 Wi-Fi 与蓝牙中继、Bonjour 发现、历史离线阅读和应用内拍照。可以从系统相机或相册分享照片。

## 扫码和连接排查

- 取景时让完整二维码占画面一半以上，点击画面对焦。支持变焦的手机可点右上角「放大」。左上角「关闭」和系统返回均可退出。
- 如果扫码后显示「无法连接电脑」，先检查 Android 的 Tailscale → Settings → App split tunneling。若显示 Included apps，在列表里勾选「知识秘书」并返回。若使用排除模式，确认知识秘书没有被排除。已有其他应用可以连接，并不代表新安装的应用能走同一条线路。
- 电脑收到请求后，先核对两端六位数，再允许配对。此时不要刷新二维码，刷新会清除待审批请求。
- 开发调试时，Android 11 及以上可通过已授权的 USB 调试连接，将电脑当前的配对二维码 PNG 写入应用专属外部目录 `Android/data/io.github.stellarstar255.secretary.android/files/pair-once.png`，重新进入「连接」页，选择「从 USB 导入配对码」。导入后删除图片，连接和审批仍使用正常的 HTTPS 流程。不要将配对图片存入共享相册。

## 本机构建

使用 JDK 17、Android SDK Platform 35、Build Tools 35.0.1，设置 `JAVA_HOME`、`ANDROID_HOME` 并将 JDK 的 bin 加入 PATH。从仓库根目录执行以下命令。脚本校验依赖 SHA-256，使用本地调试密钥签名，不用于正式发布。

```sh
bash android/build.sh
adb install -r android/build/Stellar-Secretary-Android.apk
```

扫码使用 ZXing Core 和 ZXing-C++，图像仅在手机内存中处理。扫码、凭据存储与构建脚本改编自 [Stellar Smart Terminal](https://github.com/StellarStar255/stellar_smart_terminal) 的 Android 项目，见 [MIT 许可](LICENSE-Smart-Terminal)。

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

用构建脚本已校验的 ZXing Core 测试四种方向和两种二维码尺寸。

```sh
core="${XDG_CACHE_HOME:-$HOME/.cache}/stellar-terminal-android/core-3.5.3.jar"
mkdir -p android/build/qrtest
javac -cp "$core" -d android/build/qrtest android/src/PairingQr.java android/tests/QrChecks.java
java -cp "android/build/qrtest:$core" io.github.stellarstar255.secretary.android.QrChecks
```
