// 给 Vant 的弹层组件（Popup、ActionSheet、Dialog）套一层：打开时压一条历史记录，安卓返回键（popstate）关掉它。
// main.js 用它覆盖全局注册的 van-popup / van-action-sheet / van-dialog，卡片里的 <van-popup> 不用逐个改。
// props、attrs、插槽原样透传给 Vant 原组件；只接管 show 和 update:show。
import { defineComponent, getCurrentInstance, h, onBeforeUnmount, watch } from 'vue'
import { sheetEntry } from './backstack'

export function backAware(Inner) {
  return defineComponent({
    name: `BackAware${Inner.name || ''}`,
    inheritAttrs: false,
    props: { show: Boolean },
    emits: ['update:show'],
    setup(props, { attrs, slots, emit }) {
      const self = getCurrentInstance()
      const entry = sheetEntry(() => emit('update:show', false))
      watch(() => props.show, (v) => (v ? entry.open() : entry.close()), { immediate: true })
      onBeforeUnmount(() => entry.close())
      return () => {
        const vnode = h(Inner, {
          closeOnPopstate: false, // Dialog、ActionSheet 默认在 popstate 时自己关；这里统一由 backstack 决定关哪一层
          ...attrs,
          show: props.show,
          'onUpdate:show': (v) => emit('update:show', v),
        }, slots)
        // Vant 弹层用自己 vnode 上的 scopeId 给弹层根节点加 data-v-xxx（父组件 scoped 样式里的 .amount-pop 等要靠它），
        // 隔了一层包装就要把父组件的 scopeId 传下去
        vnode.scopeId = self.vnode.scopeId
        return vnode
      }
    },
  })
}

// 覆盖 app.use(Vant) 已注册的同名组件（Vant 同时注册 van-popup 和 VanPopup 两个名字，模板按原样的名字先查）
export function overrideVant(app, name, Inner) {
  const wrapped = backAware(Inner)
  const registry = app._context.components
  for (const key of [`van-${name}`, `Van${name.replace(/(^|-)(\w)/g, (_, __, c) => c.toUpperCase())}`]) {
    delete registry[key] // 直接再注册会在开发模式报「已注册」警告
    app.component(key, wrapped)
  }
}
