#ifndef JOBS_BINDING_SUPPORT_H
#define JOBS_BINDING_SUPPORT_H

// Helpers shared by the generated wrappers of the jobs module.
// Not part of the wrapped library: it is only included by generated code.

#include <sbkerrors.h>

#include <memory>
#include <thread>
#include <unordered_map>

namespace JobsBinding {

using ErrorPtr = std::unique_ptr<Shiboken::Errors::Stash>;

// Python errors raised by overrides of Job::run(), keyed by the thread
// that called run(). Runner::runAll() calls run() on a worker thread,
// where shiboken can only print an error. The runAll() binding collects
// the entry after every job and raises it when runAll() returns.
// Access only while holding the GIL.
inline std::unordered_map<std::thread::id, ErrorPtr> &overrideErrors()
{
    static std::unordered_map<std::thread::id, ErrorPtr> errors;
    return errors;
}

// Takes the current Python error and keeps it for this thread. A second
// error before the first was collected is reported as unraisable.
inline void storeOverrideError()
{
    ErrorPtr &slot = overrideErrors()[std::this_thread::get_id()];
    if (slot)
        PyErr_WriteUnraisable(nullptr);
    else
        slot = std::make_unique<Shiboken::Errors::Stash>();
}

inline ErrorPtr takeOverrideError()
{
    auto &errors = overrideErrors();
    auto it = errors.find(std::this_thread::get_id());
    if (it == errors.end())
        return {};
    ErrorPtr result = std::move(it->second);
    errors.erase(it);
    return result;
}

} // namespace JobsBinding

#endif // JOBS_BINDING_SUPPORT_H
