import { beforeEach, describe, expect, it } from 'vitest'

import { ROLE_TYPE } from '@/api/enums'
import { formatFileSize, formatTokenNumber, numberFormat, toThousands } from '@/utils/number'
import { getInitialWorkspaceId } from '@/utils/workspace-selection'

describe('number utils', () => {
  it('formats file sizes with binary units', () => {
    expect(formatFileSize(null)).toBe('0 B')
    expect(formatFileSize(-1)).toBe('0 B')
    expect(formatFileSize(Number.NaN)).toBe('0 B')
    expect(formatFileSize(1023)).toBe('1023 B')
    expect(formatFileSize(1024)).toBe('1 KB')
    expect(formatFileSize(1536)).toBe('1.5 KB')
    expect(formatFileSize(1024 ** 3)).toBe('1 GB')
  })

  it('formats token counts and thousands separators', () => {
    expect(formatTokenNumber(null)).toBe('-')
    expect(formatTokenNumber(Number.POSITIVE_INFINITY)).toBe('-')
    expect(formatTokenNumber(999)).toBe('999')
    expect(formatTokenNumber(1500)).toBe('1.5K')
    expect(formatTokenNumber(1_000_000)).toBe('1.0M')
    expect(toThousands(1234567)).toBe('1,234,567')
    expect(numberFormat(999)).toBe('999')
    expect(numberFormat(1000)).toBe('1.0k')
  })
})

describe('workspace selection', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('prefers cached workspace only when it has manager role', () => {
    localStorage.setItem('workspaceId', 'cached')
    const workspaces = [
      { id: 'first', role_info: [{ role_type: ROLE_TYPE.WORKSPACE_MANAGE }] },
      { id: 'cached', role_info: [{ role_type: ROLE_TYPE.WORKSPACE_MANAGE }] },
    ]
    expect(getInitialWorkspaceId(workspaces)).toBe('cached')
  })

  it('falls back to first managed workspace and then default', () => {
    localStorage.setItem('workspaceId', 'non-managed')
    expect(
      getInitialWorkspaceId([
        { id: 'non-managed', role_info: [{ role_type: ROLE_TYPE.USER }] },
        { id: 'managed', role_info: [{ role_type: ROLE_TYPE.WORKSPACE_MANAGE }] },
      ]),
    ).toBe('managed')
    expect(getInitialWorkspaceId([])).toBe('default')
    expect(getInitialWorkspaceId(undefined)).toBe('default')
  })
})
