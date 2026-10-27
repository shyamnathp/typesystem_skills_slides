#pragma once

#include <functional>
#include <string>
#include <vector>

#if defined(_WIN32)
#  if defined(JOBS_BUILD)
#    define JOBS_API __declspec(dllexport)
#  else
#    define JOBS_API __declspec(dllimport)
#  endif
#else
#  define JOBS_API
#endif

namespace jobs {

// A unit of work. Subclass it and override run().
class JOBS_API Job
{
public:
    explicit Job(std::string name);
    Job(const Job &) = delete;
    Job &operator=(const Job &) = delete;
    virtual ~Job();

    const std::string &name() const { return m_name; }

    virtual int run();
    virtual Job *clone() const;

private:
    std::string m_name;
};

using DoneCallback = std::function<void(const std::string &name, int result)>;

class JOBS_API Runner
{
public:
    Runner() = default;
    Runner(const Runner &) = delete;
    Runner &operator=(const Runner &) = delete;
    ~Runner();

    void add(Job *job);
    void addCopies(const Job &prototype, int count);
    int runAll(const DoneCallback &onDone);

    int count() const { return int(m_jobs.size()); }
    std::vector<std::string> names() const;

private:
    std::vector<Job *> m_jobs;
};

} // namespace jobs
