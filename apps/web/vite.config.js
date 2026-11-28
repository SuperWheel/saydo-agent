import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const backend = process.env.API_BASE || 'http://127.0.0.1:8000'

// 构建时 Vite 把样式表 <link> 放在 <head> 里，浏览器要等它下载完才画第一帧，index.html 里的首屏加载页（REQ-0015）
// 在慢网下就看不到。把样式表挪到 #app 后面：加载页先画出来；入口模块脚本仍会等样式表下载完才执行，Vue 挂载时样式已就绪。
// 开发模式样式由 JS 注入，不受影响。
function stylesAfterBootScreen() {
  return {
    name: 'saydo-styles-after-boot-screen',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler(html) {
        const links = []
        const out = html.replace(/[ \t]*<link rel="stylesheet"[^>]*>\n?/g, (m) => { links.push(m.trim()); return '' })
        return links.length ? out.replace(/\s*<\/body>/, `\n    ${links.join('\n    ')}\n  </body>`) : html
      },
    },
  }
}

export default defineConfig({
  plugins: [vue(), stylesAfterBootScreen()],
  server: {
    // 默认对局域网开放（0.0.0.0）：同一网络的手机能打开 App，企业微信里的链接也能点开；本机的 127.0.0.1:5173 照常可用。
    // 显式写 IPv4：Vite 默认的 localhost 在 macOS 上只绑 [::1]。WEB_HOST=127.0.0.1 时只给本机用（端到端测试就这样起）
    host: process.env.WEB_HOST || '0.0.0.0',
    port: 5173,
    proxy: { '/api': backend, '/admin': backend, '/dev': backend },
  },
})
