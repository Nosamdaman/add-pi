project(
    'add_pi',
    ['cpp', 'cuda'],
    default_options: ['cpp_std=c++20',
    'python.install_env=auto'],
    meson_version: '>= 1.3',
    version: run_command(
        find_program('python', 'python3'),
        'utils' / 'version_processor.py',
        '--git',
        find_program('git'),
        '--repo',
        meson.project_source_root(),
        'version',
        check: true,
    ).stdout().strip(),
)

# Get the python installation we'll install into. Note that we use pure: false here as we want both the native and non-
# native code to be installed into the same platform native location.
py = import('python').find_installation(modules: ['torch'], pure: false)

# Define all the source code
source_directory = 'src'
native_source_directory = source_directory / 'native'
native_source_files = [
    native_source_directory / 'add_pi.cpp',
    native_source_directory / 'add_pi.cu',
    native_source_directory / 'registry.cpp',
]
python_source_directory = source_directory / 'python'
python_source_files = [ python_source_directory / '__init__.py', python_source_directory / '__main__.py' ]
template_source_directory = source_directory / 'templates'
dynamic_metadata_toml = template_source_directory / 'dynamic_metadata.toml.in'
dynamic_metadata_json = template_source_directory / 'dynamic_metadata.json.in'

# Define the module that will contain our build version information
version_module = 'version.py'

# Define the name of the file that will contain the git version information when building from outside a git checkout
version_file = 'VERSION.txt'

# Get the name of the directory we'll install the package into, this will be the project name
package_directory = meson.project_name()

# Define our stable ABI targets
python_stable_abi_target = '3.12'
pytorch_stable_abi_target = '2.13'
pytorch_stable_abi_target_major = pytorch_stable_abi_target.split('.')[0]
pytorch_stable_abi_target_minor = pytorch_stable_abi_target.split('.')[1]
stable_abi_script_template = 'print(hex(((0 + @0@) << 56) | ((0 + @1@) << 48)))'
stable_abi_script = stable_abi_script_template.format(pytorch_stable_abi_target_major, pytorch_stable_abi_target_minor)
stable_abi_define = run_command(py, '-c', stable_abi_script, check: true).stdout().strip()

# Define the CUDA version and architecture we're targeting
cuda_target = '13.2'
cuda_arch_list = '7.5;8.6;8.7;8.9;9.0;10.0;12.0+PTX'

# These are the modules we require from the CUDA Toolkit. For now, all we need is the main cuda runtime.
cuda_modules = ['cudart']

# Generate the dynamic metadata files pinning the required CUDA runtime version
conf_data = configuration_data()
conf_data.set('CUDART', cuda_target + '.*')
configure_file(input: dynamic_metadata_toml, output: 'dynamic_metadata.toml', configuration: conf_data)
configure_file(input: dynamic_metadata_json, output: 'dynamic_metadata.json', configuration: conf_data)

# These are paths and module names related to the PyTorch dependency. Note that they are relative to wherever the
# PyTorch package is installed, we'll fill in the actual location later.
torch_package_base = 'torch'
base_torch_include_paths = [
    torch_package_base / 'include',
    torch_package_base / 'include' / 'torch' / 'csrc' / 'api' / 'include',
]
base_torch_library_path = torch_package_base / 'lib'
torch_library_names = ['torch', 'c10', 'c10_cuda', 'torch_cpu', 'torch_cuda']

# This will be the name of the compiled shared library
native_so_module = '_native'

# These are the compilers/linkers we support
cpp_compilers = ['gcc', 'msvc']
cpp_linkers = ['ld.bfd', 'link']
cuda_compilers = ['nvcc']

# Define the common macro defines
common_defines = [
    '-DTORCH_EXTENSION_NAME=' + meson.project_name(),
    '-DNATIVE_MODULE_NAME=' + native_so_module,
    '-DTORCH_TARGET_VERSION=' + stable_abi_define,
]

# Define the common C++ compiler arguments
cpp_args = []

# Define the common CUDA compiler arguments
cuda_args = [
    '-DUSE_CUDA',
    '-D__CUDA_NO_HALF_OPERATORS__',
    '-D__CUDA_NO_HALF_CONVERSIONS__',
    '-D__CUDA_NO_BFLOAT16_CONVERSIONS__',
    '-D__CUDA_NO_HALF2_OPERATORS__',
    '--expt-relaxed-constexpr',
    '--extended-lambda',
]

# Define the arguments exclusive to GCC
gcc_cuda_args = [
    '--compiler-options=-fPIC',
    '--compiler-options=-pipe',
    '--compiler-options=-Wno-unknown-pragmas',
]
gcc_cpp_args = []

# Define the arguments exclusive to msvc
msvc_cuda_args = [
    '--compiler-options=/wd4819',
    '--compiler-options=/wd4251',
    '--compiler-options=/wd4244',
    '--compiler-options=/wd4267',
    '--compiler-options=/wd4275',
    '--compiler-options=/wd4018',
    '--compiler-options=/wd4190',
    '--compiler-options=/wd4624',
    '--compiler-options=/wd4067',
    '--compiler-options=/wd4068',
    '--compiler-options=/Zc:preprocessor',
    '-Xcudafe',
    '--diag_suppress=base_class_has_different_dll_interface',
    '-Xcudafe',
    '--diag_suppress=field_without_dll_interface',
    '-Xcudafe',
    '--diag_suppress=dll_interface_conflict_none_assumed',
    '-Xcudafe',
    '--diag_suppress=dll_interface_conflict_dllexport_assumed',
]
msvc_cpp_args = [
    '/wd4819',
    '/wd4251',
    '/wd4244',
    '/wd4267',
    '/wd4275',
    '/wd4018',
    '/wd4190',
    '/wd4624',
    '/wd4067',
    '/wd4068',
]

# These are helper scripts used to get information required during setup. They are written in Python since that's the
# one platform independent tool we know we'll have access to.
utils_dir = 'utils'
version_processor = files(utils_dir / 'version_processor.py')

# Find the git executable
git = find_program('git')

# Handle dynamic versioning with source distributions
#
# In order to improve our ability to debug issues and maintain single sources of truth for information, we use VCS (git)
# as our source of truth for version information. The is a little involved, so bear with me.
#
# The canonical source of for the version of this software is based on the latest annotated git tag that the current
# commit descends from. In practice, that commit should be semver compliant (major.minor.patch). From that tag, we count
# how many commits away we are in order to build the PEP-compliant version presented to the build frontend. This will be
# formated as X.Y.Z.postA (or X.Y.Z if we're on the tag commit). Additionally, we embed the full hash of the commit the
# tag refers to in our build and whether or not the checkout was dirty at build time. All this information can be
# extracted at configuration time with the git describe command.
#
# In addition to configuring the version property of this meson project, we'll also generate a python module named
# version that contains all this build information so users can query it at runtime. This is necessary as information
# such as the commit hash or the dirty status cannot be embedded in a PEP-compliant version string.
#
# Doing this is non-trivial and is why the version_processor script exists. That script is run initially in the project
# definition in order to get the PEP-compliant version that gets passed to the Python build front-end. That process will
# fail however if we try to build from just a source distribution. SDists strip all the VCS data out, leaving with us
# with just our project definitions and the source code itself. To solve this issue, we'll leverage an advanced feature
# within meson: sdist scripts. This lets us run arbitrary scripts during the creation of source distributions. Our sdist
# script does two things. Firstly, it creates a new file named "VERSION.txt" at the root of the repository which
# contains the output of the git describe command as computed when the sdist is built. Secondly, it rewrites this very
# meson.build file, hard-coding in the current PEP-compliant version string at the top-level project definition. That
# second part makes it so that sdist builds don't fail immediately because there is no git information. The first part
# then lets us generate our version module without needing to query git again.
#
# The following block of code is responsible for setting most of the above process up. It begins by checking for the
# existence of the VERSION.txt file. If it exists, we're building from a source distribution and that file is parsed and
# the pre-baked version information extracted. If it doesn't exist, we're building from a normal checkout, and the
# version information can be queried from git directly. Additionally, we'll add our sdist script so that the version
# information we just extracted gets baked into source distributions.
fs = import('fs')
if fs.is_file(version_file)
    describe_string = fs.read(version_file).strip()
    bake_version = true
else
    describe_string = run_command(
        py,
        version_processor,
        '--git',
        git,
        '--repo',
        meson.project_source_root(),
        'raw',
        check: true,
    ).stdout().strip()
    bake_version = false
    meson.add_dist_script(py, version_processor, '--version-string', describe_string, 'rewrite', 'VERSION.txt')
endif
message('Buiding version based on git describe string: ' + describe_string)

# Get and validate our compilers and linker
cpp_compiler = meson.get_compiler('cpp')
if cpp_compiler.get_id() not in cpp_compilers
    error('C++ compiler "' + cpp_compiler.get_id() + '" is not supported')
endif
if cpp_compiler.get_linker_id() not in cpp_linkers
    error('C++ linker "' + cpp_compiler.get_linker_id() + '" is not supported')
endif
cuda_compiler = meson.get_compiler('cuda')
if cuda_compiler.get_id() not in cuda_compilers
    error('CUDA C++ compiler "' + cuda_compiler.get_id() + '" is not supported')
endif

# Get the CUDA dependency
cuda_dep = dependency('cuda', version: cuda_target, modules: cuda_modules)

# Create the PyTorch dependency. For this we need to find the platform-specific Python installation directory where
# PyTorch is installed. Then we can find the expected libraries and headers and define our custom dependency.
py_platlib = py.get_path('platlib')
torch_includes = []
foreach torch_include: base_torch_include_paths
    torch_includes += py_platlib / torch_include
endforeach
torch_library_path = py_platlib / base_torch_library_path
torch_libraries = []
torch_link_args = []
if cpp_compiler.get_linker_id() == 'ld.bfd'
    torch_link_args += '-L' + torch_library_path
endif
foreach torch_library_name: torch_library_names
    cur_lib = cpp_compiler.find_library(torch_library_name, dirs: torch_library_path, required: true)
    if cpp_compiler.get_linker_id() == 'ld.bfd'
        torch_link_args += '-l' + torch_library_name
    elif cpp_compiler.get_linker_id() == 'link'
        torch_libraries += cur_lib
    endif
endforeach

torch_dep = declare_dependency(
    include_directories: torch_includes,
    dependencies: [torch_libraries],
    link_args: torch_link_args,
)

# Create the RPATH/RUNPATH entries required for the shared objects we link against if targeting Linux
if cpp_compiler.get_id() == 'gcc'
    install_rpath = ('$ORIGIN' / '..' / base_torch_library_path) + ':' + ('$ORIGIN' / '..' / 'nvidia' / 'cu13' / 'lib')
    message('Desired install rpath is: ' + install_rpath)
else
    install_rpath = default()
endif

## Now it's time to build up our compiler options

# The first step is to make sure out CUDA compiler targets the same C++ standard as the C++ compiler
cuda_args += '-std=' + get_option('cpp_std')

# Then we'll get the gencode arguments
cuda = import('unstable-cuda')
cuda_args += cuda.nvcc_arch_flags(cuda_dep.version(), cuda_arch_list)

# Add the common defines to both the C++ and CUDA C++ argument lists
cpp_args += common_defines
cuda_args += common_defines

# Add the platform-specific arguments
if cpp_compiler.get_id() == 'gcc'
    cpp_args += gcc_cpp_args
    cuda_args += gcc_cuda_args
elif cpp_compiler.get_id() == 'msvc'
    cpp_args += msvc_cpp_args
    cuda_args += msvc_cuda_args
endif

# Define a custom target that will generate the version.py module dynamically
#
# This is the second (or third depending on how you count the top-level project function) step of the dynamic version
# generation process described earlier. Here we'll again use the version_processor script, this time to actually
# generate the version module. We'll either pass the script the version string directly if we're building from a source
# distribution or have the script get that information dynamically if we're building from a checkout. This is important
# as it allows for editable/development installs to automatically re-generate the version information during the
# development process. Because this target is always stale, any change to the checked-out source code will affect this
# module.
version_command = [py, version_processor]
if bake_version
    version_command += ['--version-string', describe_string]
else
    version_command += ['--git', git, '--repo', meson.project_source_root()]
endif
version_command += ['generate']
version_command += ['--cpython-version', python_stable_abi_target]
version_command += ['--pytorch-version', pytorch_stable_abi_target]
version_command += ['--cuda-version', cuda_target]
version_command += ['@OUTPUT@']
custom_target(
    version_module,
    output: version_module,
    command: version_command,
    build_always_stale: true,
    install: true,
    install_dir: py.get_install_dir() / package_directory,
)

# Build the extension module
py.extension_module(
    native_so_module,
    native_source_files,
    dependencies: [cuda_dep, torch_dep],
    cuda_args: cuda_args,
    cpp_args: cpp_args,
    link_language: 'cpp',
    limited_api: python_stable_abi_target,
    subdir: package_directory,
    install: true,
    install_rpath: install_rpath,
)

# Install the standard python source files
py.install_sources(python_source_files, subdir: package_directory)
