# Inode exhaustion

## Symptom

A write fails with `No space left on device` while the affected filesystem still has free bytes.

## Diagnostics

```bash
df -h -- /path/to/affected/directory
df -hi -- /path/to/affected/directory
sudo du --inodes -x --max-depth=2 /path/to/affected/filesystem | sort -nr | head -n 15
```

Check `IUse%` on the affected mount. The same error can occur when filesystem blocks are full.

## Resolution

Identify the files consuming inodes and remove or archive confirmed disposable files. Verify that a test file can be created and that inode availability recovers. Apply retention to the source of the file growth and watch `InodeExhaustionImminent`.
