import add_pi.version as version


print("add-pi " + version.get_version())
print(" Full Version: " + version.get_full_version())
print("Release Build: " + ("yes" if version.release_build() else "no"))
print("  Commit Hash: " + version.get_commit_hash())
print("  Clean Build: " + ("yes" if version.clean_build() else "no"))
print("  CPython ABI: " + ("N/A" if version.get_cpython_abi_target() is None else version.get_cpython_abi_target()))
print("  PyTorch ABI: " + ("N/A" if version.get_pytorch_abi_target() is None else version.get_pytorch_abi_target()))
print(" CUDA Version: " + ("N/A" if version.get_cuda_target() is None else version.get_cuda_target()))
