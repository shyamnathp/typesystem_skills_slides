#ifndef JOBS_BINDING_SUPPORT_H
#define JOBS_BINDING_SUPPORT_H

#include <sbkpython.h>

namespace JobsBinding {

// The Python prototype passed to Runner.addCopies() on this thread, or
// nullptr. A Python override of Job.clone() is only called from C++ by
// Runner::addCopies(), so its result can be compared with this to reject
// an override that returns the prototype itself. Borrowed reference,
// valid only during the addCopies() call.
inline PyObject *&clonePrototype()
{
    thread_local PyObject *prototype = nullptr;
    return prototype;
}

// Sets clonePrototype() for one scope and restores the previous value,
// so that nested addCopies() calls from inside clone() work.
class ClonePrototypeScope
{
public:
    explicit ClonePrototypeScope(PyObject *prototype)
        : m_previous(clonePrototype())
    {
        clonePrototype() = prototype;
    }
    ~ClonePrototypeScope() { clonePrototype() = m_previous; }

    ClonePrototypeScope(const ClonePrototypeScope &) = delete;
    ClonePrototypeScope &operator=(const ClonePrototypeScope &) = delete;

private:
    PyObject *m_previous;
};

} // namespace JobsBinding

#endif // JOBS_BINDING_SUPPORT_H
