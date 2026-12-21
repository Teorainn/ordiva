"""Verify both desktop archives and write release notes, without network access."""
import argparse
import struct
import tarfile
import zipfile

from package import DESKTOP, DOCS, OUT, digest


def validate(target):
    exe, filename = DESKTOP[target]
    archive = OUT / filename
    files = {exe, "LICENSE", "快速开始.txt", "Third-Party-Notices.txt"}
    files.update(name + ".html" for name in DOCS.values())
    expected = sorted("Ordiva/" + name for name in files)
    if target == "windows":
        with zipfile.ZipFile(archive) as z:
            if sorted(z.namelist()) != expected or z.testzip() is not None:
                raise ValueError("Invalid Windows archive")
            data = z.read("Ordiva/" + exe)
            offset = struct.unpack_from("<I", data, 60)[0]
            if data[:2] != b"MZ" or data[offset:offset+6] != b"PE\0\0\x64\x86":
                raise ValueError("Expected Windows x86-64 executable")
    else:
        with tarfile.open(archive) as tar:
            info = tar.getmember("Ordiva/" + exe)
            if (sorted(tar.getnames()) != expected or not all(f.isfile() for f in tar)
                    or not info.mode & 0o111):
                raise ValueError("Invalid Linux archive")
            data = tar.extractfile(info).read(20)
            if data[:6] != b"\x7fELF\x02\x01" or data[18:20] != b"\x3e\x00":
                raise ValueError("Expected Linux x86-64 executable")
    return f"{digest(archive)}  {filename}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    tag = parser.parse_args().tag
    hashes = "\n".join(validate(t) for t in ("windows", "linux"))
    base = "https://github.com/Teorainn/ordiva/blob/" + tag
    text = f"""**Windows 和 Linux 桌面试玩版** · x86-64

给采运机装上策略卡，观察它们如何把第一批资源带回生产点，再用收入扩建群岛上的运输和防御网络。

## 下载与启动

| 系统 | 下载文件 | 解压后双击 |
| --- | --- | --- |
| Windows x64 | `Ordiva-windows-x86_64.zip` | `Ordiva.exe` |
| Linux x86-64 | `Ordiva-linux-x86_64.tar.gz` | `Ordiva` |

完整解压到可写目录。启动器会打开系统默认浏览器，Linux 还需 `xdg-open`。首次进入单房教程，点「运行默认策略」，第 6 步交付后余额应为 81。包内附快速开始和离线手册。

## 试玩提示

- 单机离线可玩，策略生成功能使用模拟数据。联机只适用于可信局域网，跨设备验收尚未完成。
- 关闭浏览器后世界仍会运行。请用「设置与退出 → 保存并退出 Host」结束服务。升级前先备份启动器旁的 `Ordiva-data`。
- Windows 版未签名。已用 Wine 验证启动、交付、退出与读档，原生桌面仍待复验。Web 和 iOS 仅提供源码构建入口。

## SHA-256

Windows 在 PowerShell 使用 `Get-FileHash`，Linux 使用 `sha256sum`，核对对应压缩包。

```text
{hashes}
```

[玩家手册]({base}/docs/PLAY.md) · [更新日志]({base}/CHANGELOG.md) · [构建方法]({base}/docs/BUILD.md)
"""
    (OUT / "desktop-notes.md").write_text(text, encoding="utf-8")
    print(hashes)
