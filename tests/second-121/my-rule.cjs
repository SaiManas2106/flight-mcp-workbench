'use strict'
// Replace the next line with your trusted offline decision module.
// Paths are relative to THIS file. Do not import a payment or network client.
const decide = null // e.g. require('../../src/decide.cjs')
if (typeof decide !== 'function') {
  console.error('Setup needed. Connect your existing offline decision function in my-rule.cjs.')
  throw new TypeError('Missing checkout rule')
}
module.exports = ({state, first, next, limit, maxReplacement}) => {
  // Translate field and action names here if your interface differs.
  // Leave the actual policy in the original function, not in this adapter.
  return decide({state, first, next, limit, maxReplacement})
}
