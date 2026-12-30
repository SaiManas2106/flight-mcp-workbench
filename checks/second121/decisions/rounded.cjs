'use strict'
// Deliberately wrong control. Rounding can overspend or reject an affordable seat.
const exact = require('./fixed.cjs')
module.exports = input => exact({...input, limit:Math.round(input.limit / 100) * 100})
