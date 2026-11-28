import { scryptSync } from 'node:crypto'

// 只用于测试数据库，和应用的真实配置隔离。
export const demoPayPassword = '900013'
const salt = Buffer.from('617574682d656e642d746f2d656e6421', 'hex')
const digest = scryptSync(demoPayPassword, Buffer.concat([Buffer.from('1:'), salt]), 32, {
  N: 32768, r: 8, p: 1, maxmem: 64 * 1024 * 1024,
})
export const demoPayPasswordHash = `v1:1:${salt.toString('hex')}:${digest.toString('hex')}`
