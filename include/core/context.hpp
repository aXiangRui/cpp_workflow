#pragma once

#include <any>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>

namespace workflow
{
    class Context
    {
    public:
        Context() = default;

        template <typename T>
        void set(std::string key, T value)
        {
            validate_key(key);

            // 先构造新值，构造失败时不在容器里留下空项。
            std::any candidate(std::in_place_type<T>, std::move_if_noexcept(value));
            values_.insert_or_assign(std::move(key), std::move(candidate));
        }

        template <typename T>
        const T& get(std::string_view key) const
        {
            validate_key(key);
            return std::any_cast<const T&>(values_.at(std::string(key)));
        }

        bool contains(std::string_view key) const
        {
            validate_key(key);
            return values_.contains(std::string(key));
        }

        bool erase(std::string_view key)
        {
            validate_key(key);
            return values_.erase(std::string(key)) != 0;
        }

        void clear()
        {
            values_.clear();
        }

    private:
        static void validate_key(std::string_view key)
        {
            if (key.empty())
            {
                throw std::invalid_argument("Context key cannot be empty");
            }
        }

        std::unordered_map<std::string, std::any> values_;
    };
}
