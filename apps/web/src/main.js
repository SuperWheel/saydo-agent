import { createApp } from 'vue'
import Vant, { ActionSheet, Dialog, Popup } from 'vant'
import 'vant/lib/index.css'
import './theme.css'
import './style.css'
import App from './App.vue'
import IconText from './components/IconText.vue'
import { overrideVant } from './backAware'

const app = createApp(App).use(Vant).component('IconText', IconText)
// 弹层打开时压一条历史记录，安卓壳里按返回键先关弹层，不直接退出 App（见 backstack.js）
overrideVant(app, 'popup', Popup)
overrideVant(app, 'action-sheet', ActionSheet)
overrideVant(app, 'dialog', Dialog)
app.mount('#app')
